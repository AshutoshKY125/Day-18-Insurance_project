"""Claim lifecycle: one transition table, like the order state machine (ADR 0012).

    draft --submit--> submitted --assessed--> awaiting_review --approve--> approved
                          |                         ^          --reject---> rejected
                          '-------assessment_failed-'

``submitted`` means "the AI assessment is running". Whatever happens to the model, the claim
ends in ``awaiting_review``: a person always makes the final decision.
"""

from enum import StrEnum


class ClaimStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class Trigger(StrEnum):
    SUBMIT = "submit"
    ASSESSED = "assessed"
    REASSESS = "reassess"
    APPROVE = "approve"
    REJECT = "reject"


TRANSITIONS: dict[tuple[ClaimStatus, Trigger], ClaimStatus] = {
    (ClaimStatus.DRAFT, Trigger.SUBMIT): ClaimStatus.SUBMITTED,
    (ClaimStatus.SUBMITTED, Trigger.ASSESSED): ClaimStatus.AWAITING_REVIEW,
    (ClaimStatus.AWAITING_REVIEW, Trigger.REASSESS): ClaimStatus.SUBMITTED,
    (ClaimStatus.AWAITING_REVIEW, Trigger.APPROVE): ClaimStatus.APPROVED,
    (ClaimStatus.AWAITING_REVIEW, Trigger.REJECT): ClaimStatus.REJECTED,
}

STATUS_LABELS: dict[ClaimStatus, str] = {
    ClaimStatus.DRAFT: "Draft",
    ClaimStatus.SUBMITTED: "Submitted: being checked",
    ClaimStatus.AWAITING_REVIEW: "With a claims officer",
    ClaimStatus.APPROVED: "Approved",
    ClaimStatus.REJECTED: "Rejected",
}


def next_status(current: str, trigger: Trigger) -> ClaimStatus | None:
    return TRANSITIONS.get((ClaimStatus(current), trigger))
