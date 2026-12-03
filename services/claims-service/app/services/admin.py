"""Claims officer (admin) use cases: the review queue, the dashboard, the decision."""

import logging
from collections.abc import Callable

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.catalog import spec_for
from app.domain.state import STATUS_LABELS, ClaimStatus, Trigger
from app.models import Claim
from app.schemas import (
    AdminClaimItem,
    AdminClaimOut,
    Assessment,
    ClaimStats,
    ContactOut,
    DecisionIn,
    PolicyOut,
    RuleCheckOut,
)
from app.services.claims import Notify, _move, out_fields
from insurewise_common.clock import utcnow
from insurewise_common.errors import NotFoundError, ValidationFailedError
from insurewise_common.money import format_inr
from insurewise_common.pagination import Page, PageParams
from insurewise_common.privacy import mask_email

logger = logging.getLogger(__name__)

#: The officer can re-run the AI while the claim waits for them (e.g. after a model outage).
REASSESSABLE = (ClaimStatus.AWAITING_REVIEW,)


def find(db: Session, public_id: str) -> Claim:
    claim = db.scalar(select(Claim).where(Claim.public_id == public_id))
    if claim is None:
        raise NotFoundError("Claim not found.", code="CLAIM_NOT_FOUND")
    return claim


def to_admin(claim: Claim) -> AdminClaimOut:
    p = claim.policy
    return AdminClaimOut(
        **out_fields(claim),
        user_id=claim.user_id,
        claimant_name=claim.claimant_name,
        claimant_email=mask_email(claim.claimant_email),  # reveal needs a reason
        policy=PolicyOut(
            order_id=p.get("order_id", claim.order_id),
            status=p.get("status", ""),
            category=p.get("category", ""),
            plan_type=p.get("plan_type", ""),
            product_name=p.get("product_name", ""),
            insurer_name=p.get("insurer_name", ""),
            policy_number=p.get("policy_number"),
            cover_start=p.get("cover_start"),
            cover_end=p.get("cover_end"),
            sum_insured_paise=p.get("sum_insured_paise"),
            vehicle_registration_number=p.get("vehicle_registration_number"),
            proposer_name=p.get("proposer_name", ""),
        ),
        rule_checks=[RuleCheckOut(**c) for c in claim.rule_checks or []],
        ai_status=claim.ai_status,
        ai_error=claim.ai_error,
        assessment=Assessment.model_validate(claim.assessment) if claim.assessment else None,
        can_decide=claim.status == ClaimStatus.AWAITING_REVIEW,
        can_reassess=claim.status in REASSESSABLE,
    )


def list_claims(
    db: Session, page: PageParams, *, status: str | None, recommendation: str | None, q: str | None
) -> Page[AdminClaimItem]:
    base = select(Claim).where(Claim.status != ClaimStatus.DRAFT)  # drafts are the customer's
    if status:
        base = base.where(Claim.status == status)
    if recommendation:
        base = base.where(Claim.recommendation == recommendation)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(
            or_(
                Claim.claim_ref.ilike(like),
                Claim.policy_number.ilike(like),
                Claim.claimant_name.ilike(like),
                Claim.claimant_email.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Claim.submitted_at.desc(), Claim.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        AdminClaimItem(
            id=c.public_id,
            claim_ref=c.claim_ref or "",
            status=c.status,
            status_label=STATUS_LABELS[ClaimStatus(c.status)],
            claim_type_label=spec_for(c.claim_type).label,
            claimant_name=c.claimant_name,
            user_id=c.user_id,
            policy_number=c.policy_number,
            claimed_display=format_inr(c.claimed_amount_paise),
            incident_date=c.incident_date,
            ai_status=c.ai_status,
            recommendation=c.recommendation,
            confidence=c.confidence,
            failed_checks=sum(1 for r in c.rule_checks or [] if r.get("status") == "fail"),
            submitted_at=c.submitted_at,
        )
        for c in rows
    ]
    return Page[AdminClaimItem](items=items, total=total, page=page.page, page_size=page.page_size)


def stats(db: Session) -> ClaimStats:
    rows = db.scalars(select(Claim).where(Claim.status != ClaimStatus.DRAFT)).all()
    by_status: dict[str, int] = {}
    for c in rows:
        by_status[c.status] = by_status.get(c.status, 0) + 1
    waiting = [c for c in rows if c.status == ClaimStatus.AWAITING_REVIEW]
    decided = [c for c in rows if c.status in (ClaimStatus.APPROVED, ClaimStatus.REJECTED)]
    agreed = sum(
        1
        for c in decided
        if c.recommendation
        and (c.recommendation == "approve") == (c.status == ClaimStatus.APPROVED)
    )
    confidences = [c.confidence for c in rows if c.confidence is not None]
    return ClaimStats(
        total=len(rows),
        by_status=by_status,
        awaiting_review=len(waiting),
        ai_recommends_approve=sum(1 for c in waiting if c.recommendation == "approve"),
        ai_recommends_reject=sum(1 for c in waiting if c.recommendation == "reject"),
        claimed_awaiting_paise=sum(c.claimed_amount_paise for c in waiting),
        approved_paise=sum(
            c.approved_amount_paise or 0 for c in rows if c.status == ClaimStatus.APPROVED
        ),
        average_confidence=round(sum(confidences) / len(confidences)) if confidences else None,
        officer_agreed_with_ai=agreed,
        officer_overrode_ai=len([c for c in decided if c.recommendation]) - agreed,
    )


def decide(
    db: Session, claim: Claim, body: DecisionIn, officer_id: int, notify: Notify
) -> AdminClaimOut:
    approve = body.decision == "approve"
    amount: int | None = None
    if approve:
        amount = body.approved_amount_paise or claim.claimed_amount_paise
        if amount > claim.claimed_amount_paise:
            raise ValidationFailedError(
                "The approved amount cannot exceed the claimed amount.", code="AMOUNT_TOO_HIGH"
            )
    follows = claim.recommendation == body.decision
    _move(
        claim,
        Trigger.APPROVE if approve else Trigger.REJECT,
        f"{'Approved' if approve else 'Rejected'} by a claims officer"
        + (f" ({format_inr(amount)})" if amount else "")
        + (" in line with" if follows else " against")
        + " the AI recommendation",
    )
    claim.decision_note = body.note.strip()
    claim.approved_amount_paise = amount
    claim.decided_by = officer_id
    claim.decided_at = utcnow()
    db.commit()
    notify(
        "claim_approved" if approve else "claim_rejected",
        dedupe_key=f"claim-decision-{claim.public_id}",
        to_email=claim.claimant_email,
        to_name=claim.claimant_name,
        user_id=claim.user_id,
        data={
            "claim_ref": claim.claim_ref,
            "policy_number": claim.policy_number,
            "claimed": format_inr(claim.claimed_amount_paise),
            "approved": format_inr(amount) if amount else None,
            "note": claim.decision_note,
        },
    )
    logger.info("claim decided", extra={"decision": body.decision, "follows_ai": follows})
    return to_admin(claim)


def start_reassessment(db: Session, claim: Claim) -> Claim:
    _move(claim, Trigger.REASSESS, "Assessment re-run requested by a claims officer")
    claim.ai_status = "running"
    db.commit()
    return claim


RunAssessment = Callable[[str], None]


def contact(claim: Claim) -> ContactOut:
    """Unmasked contact details. The route requires a reason; the gateway logs it."""
    logger.info("claimant contact revealed", extra={"claim": claim.claim_ref})
    return ContactOut(claimant_name=claim.claimant_name, claimant_email=claim.claimant_email)
