"""Customer use cases: create a claim, attach proofs, submit it, follow it."""

import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients.services import Clients
from app.domain import rules
from app.domain.catalog import (
    CLAIM_TYPES,
    DOCUMENT_TYPES,
    ClaimType,
    ClaimTypeSpec,
    spec_for,
)
from app.domain.state import STATUS_LABELS, ClaimStatus, Trigger, next_status
from app.models import Claim, ClaimDocument, ClaimEvent
from app.schemas import (
    ClaimCreate,
    ClaimListItem,
    ClaimOut,
    ClaimTypeOut,
    DocTypeOut,
    DocumentOut,
    FieldOptionOut,
    FieldSpecOut,
    HistoryItem,
    RequirementsOut,
)
from app.services import documents as docs
from insurewise_common.blob import BlobStore, BlobStoreError
from insurewise_common.clock import today_ist, utcnow
from insurewise_common.errors import ConflictError, NotFoundError, ValidationFailedError
from insurewise_common.money import format_inr
from insurewise_common.pagination import Page, PageParams

logger = logging.getLogger(__name__)

Notify = Callable[..., None]
ISSUED = "issued"


# ------------------------------------------------------------------ form specification
def _doc_out(key: str) -> DocTypeOut:
    d = DOCUMENT_TYPES[key]
    return DocTypeOut(key=d.key, label=d.label, hint=d.hint)


def _type_out(spec: ClaimTypeSpec) -> ClaimTypeOut:
    return ClaimTypeOut(
        type=spec.type.value,
        label=spec.label,
        description=spec.description,
        categories=list(spec.categories),
        fields=[
            FieldSpecOut(
                key=f.key,
                label=f.label,
                kind=f.kind,
                required=f.required,
                hint=f.hint,
                options=[FieldOptionOut(value=v, label=lbl) for v, lbl in f.options],
                max_length=f.max_length,
            )
            for f in spec.fields
        ],
        required_documents=[_doc_out(k) for k in spec.required_documents],
        optional_documents=[_doc_out(k) for k in spec.optional_documents],
    )


def requirements(max_documents: int, max_document_bytes: int) -> RequirementsOut:
    from app.domain.catalog import MIN_DESCRIPTION_CHARS

    return RequirementsOut(
        claim_types=[_type_out(s) for s in CLAIM_TYPES.values()],
        min_description_chars=MIN_DESCRIPTION_CHARS,
        max_documents=max_documents,
        max_document_bytes=max_document_bytes,
    )


def _validate_details(spec: ClaimTypeSpec, raw: dict[str, str]) -> dict[str, str]:
    """Keep only known fields; check required ones, options, dates and lengths."""
    errors: list[dict[str, Any]] = []
    clean: dict[str, str] = {}
    for f in spec.fields:
        value = (raw.get(f.key) or "").strip()
        loc = ["body", "details", f.key]
        if not value:
            if f.required:
                errors.append({"loc": loc, "msg": f"{f.label} is required."})
            continue
        if len(value) > f.max_length:
            errors.append({"loc": loc, "msg": f"At most {f.max_length} characters."})
        if f.kind == "select" and value not in {v for v, _ in f.options}:
            errors.append({"loc": loc, "msg": "Choose one of the options."})
        if f.kind == "date":
            try:
                if date.fromisoformat(value) > today_ist():
                    errors.append({"loc": loc, "msg": "This date cannot be in the future."})
            except ValueError:
                errors.append({"loc": loc, "msg": "Use the format YYYY-MM-DD."})
        clean[f.key] = value
    admitted, discharged = clean.get("admission_date"), clean.get("discharge_date")
    if admitted and discharged and discharged < admitted:
        errors.append(
            {"loc": ["body", "details", "discharge_date"], "msg": "Discharge is before admission."}
        )
    if errors:
        raise ValidationFailedError(
            "Some claim details need fixing.",
            code="INVALID_CLAIM_DETAILS",
            details={"fields": errors},
        )
    return clean


# ------------------------------------------------------------------ helpers
def _move(claim: Claim, trigger: Trigger, note: str) -> None:
    target = next_status(claim.status, trigger)
    if target is None:
        raise ConflictError(
            f"This claim is '{STATUS_LABELS[ClaimStatus(claim.status)]}': it cannot change now.",
            code="INVALID_CLAIM_STATE",
        )
    claim.history.append(ClaimEvent(from_status=claim.status, to_status=target, note=note))
    claim.status = target


def owned(db: Session, user_id: int, public_id: str) -> Claim:
    claim = db.scalar(select(Claim).where(Claim.public_id == public_id))
    if claim is None or claim.user_id != user_id:  # same 404: never confirm others' claims
        raise NotFoundError("Claim not found.", code="CLAIM_NOT_FOUND")
    return claim


def _document(claim: Claim, doc_id: str) -> ClaimDocument:
    for d in claim.documents:
        if d.public_id == doc_id:
            return d
    raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")


def missing_documents(claim: Claim) -> list[str]:
    have = {d.doc_type for d in claim.documents}
    return [k for k in spec_for(claim.claim_type).required_documents if k not in have]


def duplicate_documents(db: Session, claim: Claim) -> list[str]:
    """File names of this claim's documents that were already used in another claim."""
    hashes = {d.sha256: d.file_name for d in claim.documents}
    if not hashes:
        return []
    used = db.scalars(
        select(ClaimDocument.sha256).where(
            ClaimDocument.sha256.in_(hashes), ClaimDocument.claim_id != claim.id
        )
    ).all()
    return sorted({hashes[h] for h in used})


# ------------------------------------------------------------------ use cases
def create(db: Session, user_id: int, body: ClaimCreate, clients: Clients) -> Claim:
    try:
        spec = spec_for(body.claim_type)
    except ValueError as exc:
        raise ValidationFailedError("Unknown claim type.", code="UNKNOWN_CLAIM_TYPE") from exc
    if body.incident_date > today_ist():
        raise ValidationFailedError(
            "The incident date cannot be in the future.", code="INCIDENT_IN_FUTURE"
        )
    details = _validate_details(spec, body.details)

    policy = clients.orders.policy(body.order_id)
    if policy["user_id"] != user_id:
        raise NotFoundError("Policy not found.", code="POLICY_NOT_FOUND")
    if policy["status"] != ISSUED:
        raise ValidationFailedError(
            "Claims can only be made on an active policy.", code="POLICY_NOT_ACTIVE"
        )
    if policy["category"] not in spec.categories:
        raise ValidationFailedError(
            f"A '{spec.label}' claim cannot be made on this policy.", code="CLAIM_TYPE_NOT_ALLOWED"
        )

    claim = Claim(
        user_id=user_id,
        status=ClaimStatus.DRAFT,
        order_id=body.order_id,
        policy_number=policy.get("policy_number"),
        category=policy["category"],
        claim_type=spec.type.value,
        incident_date=body.incident_date,
        claimed_amount_paise=body.claimed_amount_paise,
        description=body.description.strip(),
        details=details,
        policy=policy,
        claimant_name=policy.get("buyer_name") or policy.get("proposer_name"),
        claimant_email=policy.get("buyer_email"),
    )
    claim.history.append(ClaimEvent(to_status=ClaimStatus.DRAFT, note="Claim started"))
    db.add(claim)
    db.flush()
    claim.claim_ref = f"CLM-{utcnow().year}-{claim.id:06d}"
    db.commit()
    return claim


def add_document(
    db: Session,
    claim: Claim,
    *,
    doc_type: str,
    file_name: str | None,
    data: bytes,
    store: BlobStore | None,
    max_documents: int,
    max_pages: int,
) -> ClaimDocument:
    if claim.status != ClaimStatus.DRAFT:
        raise ConflictError(
            "Documents can only be added before submitting.", code="CLAIM_SUBMITTED"
        )
    if doc_type not in DOCUMENT_TYPES:
        raise ValidationFailedError("Unknown document type.", code="UNKNOWN_DOCUMENT_TYPE")
    if len(claim.documents) >= max_documents:
        raise ValidationFailedError(
            f"A claim can have at most {max_documents} documents.", code="TOO_MANY_DOCUMENTS"
        )
    pages = docs.read_pages(data, max_pages=max_pages)
    if store is None:
        raise docs.storage_unavailable()
    doc = ClaimDocument(
        doc_type=doc_type,
        file_name=docs.safe_file_name(file_name),
        size_bytes=len(data),
        sha256=docs.sha256(data),
        page_count=len(pages),
        blob_name="",
        pages=pages,
    )
    claim.documents.append(doc)
    db.flush()  # assigns public ids, which name the blob
    doc.blob_name = f"claims/{claim.public_id}/{doc.public_id}.pdf"
    try:
        store.put(doc.blob_name, data, docs.PDF_CONTENT_TYPE)
    except BlobStoreError as exc:
        db.rollback()
        raise docs.storage_unavailable() from exc
    db.commit()
    return doc


def remove_document(db: Session, claim: Claim, doc_id: str, store: BlobStore | None) -> None:
    if claim.status != ClaimStatus.DRAFT:
        raise ConflictError(
            "Documents can only be removed before submitting.", code="CLAIM_SUBMITTED"
        )
    doc = _document(claim, doc_id)
    if store is None:
        raise docs.storage_unavailable()
    try:
        store.delete(doc.blob_name)
    except BlobStoreError as exc:
        raise docs.storage_unavailable() from exc
    claim.documents.remove(doc)
    db.commit()


def document_file(claim: Claim, doc_id: str, store: BlobStore | None) -> tuple[str, bytes]:
    doc = _document(claim, doc_id)
    if store is None:
        raise docs.storage_unavailable()
    try:
        data = store.get(doc.blob_name)
    except BlobStoreError as exc:
        raise docs.storage_unavailable() from exc
    if data is None:
        raise NotFoundError("The document file is missing.", code="DOCUMENT_NOT_FOUND")
    return doc.file_name, data


def delete_draft(db: Session, claim: Claim, store: BlobStore | None) -> None:
    if claim.status != ClaimStatus.DRAFT:
        raise ConflictError("Only a draft claim can be deleted.", code="CLAIM_SUBMITTED")
    for doc in list(claim.documents):
        remove_document(db, claim, doc.public_id, store)
    db.delete(claim)
    db.commit()


def submit(db: Session, claim: Claim, notify: Notify) -> Claim:
    missing = missing_documents(claim)
    if missing:
        raise ValidationFailedError(
            "Please attach every required document before submitting.",
            code="DOCUMENTS_MISSING",
            details={"missing": missing},
        )
    _move(claim, Trigger.SUBMIT, "Submitted with declaration; automatic checks started")
    claim.submitted_at = utcnow()
    db.commit()
    notify(
        "claim_received",
        dedupe_key=f"claim-received-{claim.public_id}",
        to_email=claim.claimant_email,
        to_name=claim.claimant_name,
        user_id=claim.user_id,
        data={
            "claim_ref": claim.claim_ref,
            "policy_number": claim.policy_number,
            "claim_type": spec_for(claim.claim_type).label,
            "amount": format_inr(claim.claimed_amount_paise),
        },
    )
    return claim


# ------------------------------------------------------------------ reads
def doc_dto(d: ClaimDocument) -> DocumentOut:
    return DocumentOut(
        id=d.public_id,
        doc_type=d.doc_type,
        doc_type_label=DOCUMENT_TYPES[d.doc_type].label,
        file_name=d.file_name,
        size_bytes=d.size_bytes,
        page_count=d.page_count,
        uploaded_at=d.created_at,
    )


def out_fields(claim: Claim) -> dict[str, Any]:
    """The customer-visible fields, shared by the customer and the admin views."""
    status = ClaimStatus(claim.status)
    missing = missing_documents(claim)
    return {
        "id": claim.public_id,
        "claim_ref": claim.claim_ref or "",
        "status": claim.status,
        "status_label": STATUS_LABELS[status],
        "claim_type": claim.claim_type,
        "claim_type_label": spec_for(claim.claim_type).label,
        "category": claim.category,
        "order_id": claim.order_id,
        "policy_number": claim.policy_number,
        "product_name": claim.policy.get("product_name", ""),
        "insurer_name": claim.policy.get("insurer_name", ""),
        "incident_date": claim.incident_date,
        "claimed_amount_paise": claim.claimed_amount_paise,
        "claimed_display": format_inr(claim.claimed_amount_paise),
        "description": claim.description,
        "details": claim.details,
        "documents": [doc_dto(d) for d in claim.documents],
        "missing_documents": [_doc_out(k) for k in missing],
        "can_edit": status is ClaimStatus.DRAFT,
        "can_submit": status is ClaimStatus.DRAFT and not missing,
        "decision_note": claim.decision_note,
        "approved_amount_paise": claim.approved_amount_paise,
        "history": [
            HistoryItem(status=h.to_status, note=h.note, at=h.created_at) for h in claim.history
        ],
        "created_at": claim.created_at,
        "submitted_at": claim.submitted_at,
        "decided_at": claim.decided_at,
    }


def to_out(claim: Claim) -> ClaimOut:
    return ClaimOut(**out_fields(claim))


def list_for_user(db: Session, user_id: int, page: PageParams) -> Page[ClaimListItem]:
    base = select(Claim).where(Claim.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Claim.created_at.desc(), Claim.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        ClaimListItem(
            id=c.public_id,
            claim_ref=c.claim_ref or "",
            status=c.status,
            status_label=STATUS_LABELS[ClaimStatus(c.status)],
            claim_type_label=spec_for(c.claim_type).label,
            policy_number=c.policy_number,
            product_name=c.policy.get("product_name", ""),
            claimed_display=format_inr(c.claimed_amount_paise),
            incident_date=c.incident_date,
            created_at=c.created_at,
        )
        for c in rows
    ]
    return Page[ClaimListItem](items=items, total=total, page=page.page, page_size=page.page_size)


def run_rule_checks(db: Session, claim: Claim) -> list[rules.RuleCheck]:
    return rules.run_checks(
        claim_type=claim.claim_type,
        incident_date=claim.incident_date,
        claimed_amount_paise=claim.claimed_amount_paise,
        details=claim.details,
        policy=claim.policy,
        document_types=[d.doc_type for d in claim.documents],
        duplicate_documents=duplicate_documents(db, claim),
        submitted_on=(claim.submitted_at or utcnow()).date(),
    )


__all__ = ["ClaimType"]
