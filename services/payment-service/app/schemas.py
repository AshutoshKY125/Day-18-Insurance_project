"""Request/response models of the mock payment gateway."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.domain.methods import TestMethod


class IntentCreate(BaseModel):
    """Sent by order-service (internal)."""

    model_config = ConfigDict(extra="forbid")

    order_ref: str = Field(min_length=1, max_length=40)
    customer_id: int = Field(gt=0)
    customer_name: str | None = Field(default=None, max_length=120)
    receipt_email: str | None = Field(default=None, max_length=254)
    amount_paise: int = Field(gt=0, le=10_000_000_00)  # Rs 1 crore cap per payment
    description: str = Field(min_length=1, max_length=200)


class IntentOut(BaseModel):
    id: str
    order_ref: str
    amount_paise: int
    currency: str
    status: str
    payment_method: str | None
    failure_code: str | None
    refunded_paise: int
    created_at: datetime


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payment_method: TestMethod


class RefundCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=200)


class RefundOut(BaseModel):
    id: str
    intent_id: str
    amount_paise: int
    status: str
    created_at: datetime


class MethodOut(BaseModel):
    id: str
    label: str
    outcome: str


# ------------------------------------------------------------------------- admin (back office)
class AdminIntentOut(IntentOut):
    """A payment row for the back office: who paid and what for."""

    customer_id: int
    customer_name: str | None
    description: str
    succeeded_at: datetime | None


class PaymentStats(BaseModel):
    payments_total: int
    by_status: dict[str, int]
    captured_paise: int  # money received (succeeded, including later refunded ones)
    refunded_paise: int
    refunds_count: int
