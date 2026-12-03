"""Request/response models."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TemplateName = Literal[
    "welcome",
    "policy_issued",
    "payment_receipt",
    "payment_failed",
    "order_cancelled",
    "refund_processed",
    "claim_received",
    "claim_approved",
    "claim_rejected",
]


class Recipient(BaseModel):
    # A light syntax check; the sending services already validated real addresses.
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    name: str | None = Field(default=None, max_length=120)


class NotificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: TemplateName
    channel: Literal["email"] = "email"
    dedupe_key: str = Field(min_length=1, max_length=200)
    user_id: int | None = Field(default=None, gt=0)
    to: Recipient
    data: dict[str, Any] = Field(default_factory=dict)


class NotificationOut(BaseModel):
    id: str
    template: str
    subject: str
    status: str
    created_at: datetime
    duplicate: bool = False


class InboxItem(BaseModel):
    id: str
    template: str
    subject: str
    preview: str
    created_at: datetime


class InboxMessage(InboxItem):
    body_text: str
