"""Pydantic models: the KYC API contract.

Customers see their status and plain reasons. The AI's full working (extracted fields, face
and liveness judgements, risk score) is shown only to admins.
"""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class IdTypeOut(BaseModel):
    value: str
    label: str
    example: str


class RequirementsOut(BaseModel):
    id_types: list[IdTypeOut]
    max_image_bytes: int
    challenge_seconds: int


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    gender: Literal["female", "male", "other"]
    mobile: str = Field(pattern=r"^[6-9]\d{9}$")
    address_line: str = Field(min_length=5, max_length=200)
    city: str = Field(min_length=2, max_length=60)
    state: str = Field(min_length=2, max_length=60)
    pincode: str = Field(pattern=r"^[1-9]\d{5}$")
    id_type: Literal["aadhaar", "pan", "driving_licence", "passport", "voter_id"]
    id_number: str = Field(min_length=6, max_length=20)
    consent: Literal[True] = Field(
        description="I agree to my ID and a live photo being checked by an automated system "
        "and, if needed, a person, for identity verification."
    )


class ChallengeOut(BaseModel):
    code: str
    text: str
    expires_at: datetime


class FileOut(BaseModel):
    kind: str
    width: int
    height: int
    size_bytes: int
    quality_warnings: list[str]
    uploaded_at: datetime


class AuditOut(BaseModel):
    actor: str
    action: str
    detail: str
    at: datetime


class ApplicationOut(BaseModel):
    id: str
    ref: str
    status: str
    status_label: str
    full_name: str
    date_of_birth: date
    id_type: str
    id_type_label: str
    id_number_masked: str
    files: list[FileOut]
    missing: list[str]
    can_edit: bool
    can_submit: bool
    challenge: ChallengeOut | None
    reasons: list[str] = Field(description="Plain reasons when not verified.")
    created_at: datetime
    submitted_at: datetime | None
    decided_at: datetime | None


# ------------------------------------------------------------------ admin
class CheckOut(BaseModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    detail: str


class AdminItem(BaseModel):
    id: str
    ref: str
    status: str
    status_label: str
    user_id: int
    full_name: str
    id_type_label: str
    risk_score: int | None
    face_match: str | None
    liveness: str | None
    ai_status: str
    submitted_at: datetime | None


class AdminApplicationOut(ApplicationOut):
    user_id: int
    gender: str
    mobile: str
    address: str
    ai_status: str
    ai_error: str | None
    risk_score: int | None
    checks: list[CheckOut]
    ai: dict[str, Any] | None = Field(description="Raw structured output of the vision model.")
    image_mode: str | None = Field(description="How images reached the model: sas_url or inline.")
    decided_by: str | None
    review_note: str | None
    audit: list[AuditOut]
    can_decide: bool


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["verify", "reject"]
    note: str = Field(min_length=10, max_length=1000)


class KycStats(BaseModel):
    total: int
    by_status: dict[str, int]
    manual_review: int
    auto_verified: int
    auto_rejected: int
    average_risk: int | None


class ContactOut(BaseModel):
    """Personal contact data, only via the reveal endpoint (masked everywhere else)."""

    mobile: str
    address: str
