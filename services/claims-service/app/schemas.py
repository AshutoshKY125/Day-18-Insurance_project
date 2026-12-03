"""Pydantic models: the claims API contract.

Customers see their claim, documents, status and the final decision. The AI assessment
(recommendation, confidence, reasons, doubts, risks) is an internal working paper for the
claims officer, so it appears only in the admin models.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.catalog import MIN_DESCRIPTION_CHARS


# ------------------------------------------------------------------ requirements (form spec)
class FieldOptionOut(BaseModel):
    value: str
    label: str


class FieldSpecOut(BaseModel):
    key: str
    label: str
    kind: str
    required: bool
    hint: str
    options: list[FieldOptionOut]
    max_length: int


class DocTypeOut(BaseModel):
    key: str
    label: str
    hint: str


class ClaimTypeOut(BaseModel):
    type: str
    label: str
    description: str
    categories: list[str]
    fields: list[FieldSpecOut]
    required_documents: list[DocTypeOut]
    optional_documents: list[DocTypeOut]


class RequirementsOut(BaseModel):
    claim_types: list[ClaimTypeOut]
    min_description_chars: int
    max_documents: int
    max_document_bytes: int


# ------------------------------------------------------------------ customer side
class ClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=1, max_length=36, description="The issued policy's order id")
    claim_type: str
    incident_date: date
    claimed_amount_paise: int = Field(gt=0, le=10_000_000_000)
    description: str = Field(
        min_length=MIN_DESCRIPTION_CHARS,
        max_length=4000,
        description="What happened, in your own words.",
    )
    details: dict[str, str] = Field(default_factory=dict)


class ClaimSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declaration: Literal[True] = Field(
        description="I declare the information and documents are true and complete."
    )


class DocumentOut(BaseModel):
    id: str
    doc_type: str
    doc_type_label: str
    file_name: str
    size_bytes: int
    page_count: int
    uploaded_at: datetime


class HistoryItem(BaseModel):
    status: str
    note: str
    at: datetime


class ClaimOut(BaseModel):
    id: str
    claim_ref: str
    status: str
    status_label: str
    claim_type: str
    claim_type_label: str
    category: str
    order_id: str
    policy_number: str | None
    product_name: str
    insurer_name: str
    incident_date: date
    claimed_amount_paise: int
    claimed_display: str
    description: str
    details: dict[str, str]
    documents: list[DocumentOut]
    missing_documents: list[DocTypeOut]
    can_edit: bool
    can_submit: bool
    decision_note: str | None
    approved_amount_paise: int | None
    history: list[HistoryItem]
    created_at: datetime
    submitted_at: datetime | None
    decided_at: datetime | None


class ClaimListItem(BaseModel):
    id: str
    claim_ref: str
    status: str
    status_label: str
    claim_type_label: str
    policy_number: str | None
    product_name: str
    claimed_display: str
    incident_date: date
    created_at: datetime


# ------------------------------------------------------------------ assessment (admin only)
class Citation(BaseModel):
    source: Literal["document", "policy", "claim_form", "rule"]
    document_id: str | None = None
    document_label: str | None = None
    page: int | None = None
    line: int | None = None
    field: str | None = None
    quote: str
    verified: bool = Field(
        default=False, description="True when the quote was found in the cited source."
    )


class Point(BaseModel):
    title: str
    explanation: str
    severity: Literal["high", "medium", "low"] | None = None
    citations: list[Citation] = Field(default_factory=list)


class Assessment(BaseModel):
    mode: Literal["ai", "rules_only"]
    model: str | None
    recommendation: Literal["approve", "reject"]
    confidence: int = Field(ge=0, le=100)
    summary: str
    reasons: list[Point]
    doubts: list[Point]
    risks: list[Point]
    missing_information: list[str]
    suggested_payout_paise: int | None = None
    citations_total: int
    citations_verified: int
    notes: list[str] = Field(default_factory=list, description="Adjustments made by checks.")
    generated_at: datetime


class RuleCheckOut(BaseModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    detail: str


class PolicyOut(BaseModel):
    order_id: str
    status: str
    category: str
    plan_type: str
    product_name: str
    insurer_name: str
    policy_number: str | None
    cover_start: date | None
    cover_end: date | None
    sum_insured_paise: int | None
    vehicle_registration_number: str | None
    proposer_name: str


class AdminClaimItem(BaseModel):
    id: str
    claim_ref: str
    status: str
    status_label: str
    claim_type_label: str
    claimant_name: str | None
    user_id: int
    policy_number: str | None
    claimed_display: str
    incident_date: date
    ai_status: str
    recommendation: str | None
    confidence: int | None
    failed_checks: int
    submitted_at: datetime | None


class AdminClaimOut(ClaimOut):
    user_id: int
    claimant_name: str | None
    claimant_email: str | None
    policy: PolicyOut
    rule_checks: list[RuleCheckOut]
    ai_status: str
    ai_error: str | None
    assessment: Assessment | None
    can_decide: bool
    can_reassess: bool


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    note: str = Field(min_length=10, max_length=2000, description="Reason, shown to the customer.")
    approved_amount_paise: int | None = Field(default=None, gt=0)


class ClaimStats(BaseModel):
    total: int
    by_status: dict[str, int]
    awaiting_review: int
    ai_recommends_approve: int
    ai_recommends_reject: int
    claimed_awaiting_paise: int
    approved_paise: int
    average_confidence: int | None
    officer_agreed_with_ai: int
    officer_overrode_ai: int


class ContactOut(BaseModel):
    """Personal contact data, only via the reveal endpoint (masked everywhere else)."""

    claimant_name: str | None
    claimant_email: str | None
