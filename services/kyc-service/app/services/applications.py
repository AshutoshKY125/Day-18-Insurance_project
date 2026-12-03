"""Customer use cases: start KYC, upload the ID, take the live selfie, submit, follow it."""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.catalog import (
    ID_TYPES,
    LIVENESS_CHALLENGES,
    STATUS_LABELS,
    TRANSITIONS,
    IdType,
    KycStatus,
    id_number_valid,
    mask,
    normalise_id_number,
)
from app.domain.decision import quality_warnings
from app.models import KycApplication, KycAuditEvent, KycFile
from app.schemas import (
    ApplicationCreate,
    ApplicationOut,
    ChallengeOut,
    FileOut,
    IdTypeOut,
    RequirementsOut,
)
from app.services import images
from insurewise_common.ai_guardrails import scan_injection
from insurewise_common.blob import BlobStore, BlobStoreError
from insurewise_common.clock import utcnow
from insurewise_common.errors import (
    ConflictError,
    DependencyUnavailableError,
    NotFoundError,
    ValidationFailedError,
)

ACTIVE = (KycStatus.DRAFT, KycStatus.SUBMITTED, KycStatus.MANUAL_REVIEW, KycStatus.VERIFIED)
REQUIRED_FILES = ("id_front", "selfie")


# ------------------------------------------------------------------ helpers
def audit(app: KycApplication, actor: str, action: str, detail: str) -> None:
    app.audit.append(KycAuditEvent(actor=actor, action=action, detail=detail[:400]))


def move(app: KycApplication, target: KycStatus) -> None:
    if target not in TRANSITIONS[KycStatus(app.status)]:
        raise ConflictError(
            f"This KYC is '{STATUS_LABELS[KycStatus(app.status)]}' and cannot change now.",
            code="INVALID_KYC_STATE",
        )
    app.status = target


def id_hash(number: str, settings: Settings) -> str:
    """Keyed hash of the full ID number: finds reuse across accounts, cannot be reversed."""
    key = hashlib.sha256(b"kyc-id:" + settings.internal_api_key.get_secret_value().encode())
    return hmac.new(key.digest(), number.encode(), hashlib.sha256).hexdigest()


def storage_unavailable() -> DependencyUnavailableError:
    return DependencyUnavailableError(
        "Document storage is unavailable. Please try again shortly.", code="STORAGE_UNAVAILABLE"
    )


def owned(db: Session, user_id: int, public_id: str) -> KycApplication:
    app = db.scalar(select(KycApplication).where(KycApplication.public_id == public_id))
    if app is None or app.user_id != user_id:
        raise NotFoundError("KYC application not found.", code="KYC_NOT_FOUND")
    return app


def latest_for_user(db: Session, user_id: int) -> KycApplication | None:
    return db.scalar(
        select(KycApplication)
        .where(KycApplication.user_id == user_id)
        .order_by(KycApplication.id.desc())
        .limit(1)
    )


# ------------------------------------------------------------------ use cases
def requirements(settings: Settings) -> RequirementsOut:
    return RequirementsOut(
        id_types=[
            IdTypeOut(value=t.value, label=s.label, example=s.example) for t, s in ID_TYPES.items()
        ],
        max_image_bytes=settings.max_image_bytes,
        challenge_seconds=settings.challenge_seconds,
    )


def create(
    db: Session, user_id: int, body: ApplicationCreate, settings: Settings
) -> KycApplication:
    current = latest_for_user(db, user_id)
    if current is not None and current.status in ACTIVE:
        raise ConflictError(
            "You already have a KYC application in progress or verified.",
            code="KYC_EXISTS",
            details={"id": current.public_id, "status": current.status},
        )
    typed = (body.full_name, body.address_line, body.city, body.state)
    if any(scan_injection(text) for text in typed):  # guardrail: these reach the AI reviewer
        raise ValidationFailedError(
            "Please enter only your details as printed on your ID.", code="UNSAFE_INPUT"
        )
    id_type = IdType(body.id_type)
    number = normalise_id_number(body.id_number)
    if not id_number_valid(id_type, number):
        raise ValidationFailedError(
            f"That does not look like a {ID_TYPES[id_type].label} number "
            f"(example: {ID_TYPES[id_type].example}).",
            code="INVALID_ID_NUMBER",
        )
    app = KycApplication(
        user_id=user_id,
        status=KycStatus.DRAFT,
        full_name=body.full_name.strip(),
        date_of_birth=body.date_of_birth,
        gender=body.gender,
        mobile=body.mobile,
        address_line=body.address_line.strip(),
        city=body.city.strip(),
        state=body.state.strip(),
        pincode=body.pincode,
        id_type=id_type.value,
        id_number_masked=mask(number),  # the full number is never stored
        id_number_hash=id_hash(number, settings),
        consent_at=utcnow(),
    )
    audit(app, "customer", "created", f"Details entered; consent given; ID {mask(number)}.")
    db.add(app)
    db.flush()
    app.ref = f"KYC-{utcnow().year}-{app.id:06d}"
    db.commit()
    return app


def _store_image(
    db: Session,
    app: KycApplication,
    kind: str,
    raw: bytes,
    store: BlobStore | None,
    settings: Settings,
) -> KycFile:
    if app.status != KycStatus.DRAFT:
        raise ConflictError("Images can only be changed before submitting.", code="KYC_SUBMITTED")
    clean = images.clean(raw, max_bytes=settings.max_image_bytes, max_side=settings.max_image_side)
    if store is None:
        raise storage_unavailable()
    blob_name = f"kyc/{app.public_id}/{kind}.jpg"
    try:
        store.put(blob_name, clean.data, images.OUTPUT_TYPE)
    except BlobStoreError as exc:
        raise storage_unavailable() from exc
    for old in [f for f in app.files if f.kind == kind]:  # a retake replaces the earlier photo
        app.files.remove(old)
    file = KycFile(
        kind=kind,
        blob_name=blob_name,
        content_type=images.OUTPUT_TYPE,
        size_bytes=len(clean.data),
        width=clean.width,
        height=clean.height,
        sha256=clean.sha256,
        quality=clean.quality,
    )
    app.files.append(file)
    warnings = quality_warnings(clean.quality, kind)
    audit(app, "customer", f"{kind}_uploaded", "; ".join(warnings) or "Image accepted.")
    db.commit()
    return file


def upload_id(
    db: Session,
    app: KycApplication,
    kind: str,
    raw: bytes,
    store: BlobStore | None,
    settings: Settings,
) -> KycFile:
    if kind not in ("id_front", "id_back"):
        raise ValidationFailedError("Use id_front or id_back.", code="UNKNOWN_FILE_KIND")
    return _store_image(db, app, kind, raw, store, settings)


def issue_challenge(db: Session, app: KycApplication) -> KycApplication:
    """A new random gesture each time: a prepared photo cannot know which one comes."""
    if app.status != KycStatus.DRAFT:
        raise ConflictError("The selfie can only be taken before submitting.", code="KYC_SUBMITTED")
    app.challenge_code = secrets.choice(sorted(LIVENESS_CHALLENGES))
    app.challenge_issued_at = utcnow()
    audit(app, "system", "challenge_issued", LIVENESS_CHALLENGES[app.challenge_code])
    db.commit()
    return app


def upload_selfie(
    db: Session,
    app: KycApplication,
    code: str,
    raw: bytes,
    store: BlobStore | None,
    settings: Settings,
) -> KycFile:
    if not app.challenge_code or code != app.challenge_code or app.challenge_issued_at is None:
        raise ValidationFailedError(
            "Start the live selfie again to get a new gesture.", code="CHALLENGE_INVALID"
        )
    if utcnow() - app.challenge_issued_at > timedelta(seconds=settings.challenge_seconds):
        raise ValidationFailedError(
            "The gesture request expired. Start the live selfie again.", code="CHALLENGE_EXPIRED"
        )
    return _store_image(db, app, "selfie", raw, store, settings)


def missing(app: KycApplication) -> list[str]:
    have = {f.kind for f in app.files}
    return [k for k in REQUIRED_FILES if k not in have]


def submit(db: Session, app: KycApplication) -> KycApplication:
    gaps = missing(app)
    if gaps:
        raise ValidationFailedError(
            "Please add the ID photo and the live selfie first.",
            code="KYC_INCOMPLETE",
            details={"missing": gaps},
        )
    move(app, KycStatus.SUBMITTED)
    app.submitted_at = utcnow()
    app.ai_status = "running"
    audit(app, "customer", "submitted", "Submitted for verification.")
    db.commit()
    return app


def delete_draft(db: Session, app: KycApplication, store: BlobStore | None) -> None:
    if app.status != KycStatus.DRAFT:
        raise ConflictError("Only a draft can be deleted.", code="KYC_SUBMITTED")
    if app.files and store is None:
        raise storage_unavailable()
    try:
        for f in app.files:
            store.delete(f.blob_name)  # type: ignore[union-attr]
    except BlobStoreError as exc:
        raise storage_unavailable() from exc
    db.delete(app)
    db.commit()


# ------------------------------------------------------------------ reads
def challenge_out(app: KycApplication, settings: Settings) -> ChallengeOut | None:
    if app.status != KycStatus.DRAFT or not app.challenge_code or not app.challenge_issued_at:
        return None
    return ChallengeOut(
        code=app.challenge_code,
        text=LIVENESS_CHALLENGES[app.challenge_code],
        expires_at=app.challenge_issued_at + timedelta(seconds=settings.challenge_seconds),
    )


def out_fields(app: KycApplication, settings: Settings) -> dict:
    status = KycStatus(app.status)
    gaps = missing(app)
    return {
        "id": app.public_id,
        "ref": app.ref or "",
        "status": app.status,
        "status_label": STATUS_LABELS[status],
        "full_name": app.full_name,
        "date_of_birth": app.date_of_birth,
        "id_type": app.id_type,
        "id_type_label": ID_TYPES[IdType(app.id_type)].label,
        "id_number_masked": app.id_number_masked,
        "files": [
            FileOut(
                kind=f.kind,
                width=f.width,
                height=f.height,
                size_bytes=f.size_bytes,
                quality_warnings=quality_warnings(f.quality, f.kind),
                uploaded_at=f.created_at,
            )
            for f in app.files
        ],
        "missing": gaps,
        "can_edit": status is KycStatus.DRAFT,
        "can_submit": status is KycStatus.DRAFT and not gaps,
        "challenge": challenge_out(app, settings),
        "reasons": app.decision_reasons or [],
        "created_at": app.created_at,
        "submitted_at": app.submitted_at,
        "decided_at": app.decided_at,
    }


def to_out(app: KycApplication, settings: Settings) -> ApplicationOut:
    return ApplicationOut(**out_fields(app, settings))
