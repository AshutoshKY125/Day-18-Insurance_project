"""KYC officer (admin) use cases: the review queue, the detail view, the manual decision."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.catalog import ID_TYPES, STATUS_LABELS, IdType, KycStatus
from app.models import KycApplication
from app.schemas import (
    AdminApplicationOut,
    AdminItem,
    AuditOut,
    CheckOut,
    ContactOut,
    KycStats,
    ReviewIn,
)
from app.services.applications import audit, move, out_fields
from insurewise_common.clock import utcnow
from insurewise_common.errors import NotFoundError
from insurewise_common.pagination import Page, PageParams
from insurewise_common.privacy import mask_phone


def find(db: Session, public_id: str) -> KycApplication:
    app = db.scalar(select(KycApplication).where(KycApplication.public_id == public_id))
    if app is None:
        raise NotFoundError("KYC application not found.", code="KYC_NOT_FOUND")
    return app


def _ai(app: KycApplication) -> dict:
    return (app.result or {}).get("ai") or {}


def _gesture(app: KycApplication) -> str | None:
    """'match' / 'mismatch' between the requested and the seen gesture (None before AI)."""
    seen = (_ai(app).get("liveness") or {}).get("gesture_seen")
    if seen is None:
        return None
    return "match" if seen == app.challenge_code else "mismatch"


def to_admin(app: KycApplication, settings: Settings) -> AdminApplicationOut:
    result = app.result or {}
    return AdminApplicationOut(
        **out_fields(app, settings),
        user_id=app.user_id,
        gender=app.gender,
        mobile=mask_phone(app.mobile),  # reveal needs a reason
        address=f"(street hidden), {app.city}, {app.state} {app.pincode}",
        ai_status=app.ai_status,
        ai_error=app.ai_error,
        risk_score=app.risk_score,
        checks=[CheckOut(**c) for c in result.get("checks", [])],
        ai=result.get("ai"),
        image_mode=result.get("image_mode"),
        decided_by=app.decided_by,
        review_note=app.review_note,
        audit=[
            AuditOut(actor=e.actor, action=e.action, detail=e.detail, at=e.created_at)
            for e in app.audit
        ],
        can_decide=app.status == KycStatus.MANUAL_REVIEW,
    )


def list_applications(
    db: Session, page: PageParams, *, status: str | None, q: str | None
) -> Page[AdminItem]:
    base = select(KycApplication).where(KycApplication.status != KycStatus.DRAFT)
    if status:
        base = base.where(KycApplication.status == status)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(or_(KycApplication.ref.ilike(like), KycApplication.full_name.ilike(like)))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(KycApplication.submitted_at.desc(), KycApplication.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        AdminItem(
            id=a.public_id,
            ref=a.ref or "",
            status=a.status,
            status_label=STATUS_LABELS[KycStatus(a.status)],
            user_id=a.user_id,
            full_name=a.full_name,
            id_type_label=ID_TYPES[IdType(a.id_type)].label,
            risk_score=a.risk_score,
            face_match=(_ai(a).get("face") or {}).get("comparison"),
            liveness=_gesture(a),
            ai_status=a.ai_status,
            submitted_at=a.submitted_at,
        )
        for a in rows
    ]
    return Page[AdminItem](items=items, total=total, page=page.page, page_size=page.page_size)


def stats(db: Session) -> KycStats:
    rows = db.scalars(select(KycApplication).where(KycApplication.status != KycStatus.DRAFT)).all()
    by_status: dict[str, int] = {}
    for a in rows:
        by_status[a.status] = by_status.get(a.status, 0) + 1
    risks = [a.risk_score for a in rows if a.risk_score is not None]
    return KycStats(
        total=len(rows),
        by_status=by_status,
        manual_review=by_status.get(KycStatus.MANUAL_REVIEW, 0),
        auto_verified=sum(
            1 for a in rows if a.status == KycStatus.VERIFIED and a.decided_by == "system"
        ),
        auto_rejected=sum(
            1 for a in rows if a.status == KycStatus.REJECTED and a.decided_by == "system"
        ),
        average_risk=round(sum(risks) / len(risks)) if risks else None,
    )


def review(db: Session, app: KycApplication, body: ReviewIn, officer_id: int) -> KycApplication:
    target = KycStatus.VERIFIED if body.decision == "verify" else KycStatus.REJECTED
    move(app, target)
    app.decided_by, app.decided_at = f"admin:{officer_id}", utcnow()
    app.review_note = body.note.strip()
    if target is KycStatus.REJECTED:
        app.decision_reasons = [app.review_note]
    audit(app, f"admin:{officer_id}", target.value, app.review_note)
    db.commit()
    return app


def start_reverify(db: Session, app: KycApplication, officer_id: int) -> KycApplication:
    move(app, KycStatus.SUBMITTED)
    app.ai_status = "running"
    audit(app, f"admin:{officer_id}", "reverify", "Verification re-run requested.")
    db.commit()
    return app


def reveal_contact(db: Session, app: KycApplication, officer_id: int, reason: str) -> ContactOut:
    """Unmasked mobile and address; the reveal and its reason go into the audit log."""
    audit(app, f"admin:{officer_id}", "pii_revealed", f"Contact details viewed. Reason: {reason}")
    db.commit()
    return ContactOut(
        mobile=app.mobile,
        address=f"{app.address_line}, {app.city}, {app.state} {app.pincode}",
    )
