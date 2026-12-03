"""Request/response models for orders."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Proposer(BaseModel):
    """The person buying the policy (and, here, the person insured)."""

    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    phone: str = Field(pattern=r"^[6-9]\d{9}$")

    @field_validator("date_of_birth")
    @classmethod
    def _plausible(cls, value: date) -> date:
        if value > date.today() or value.year < 1920:
            raise ValueError("date of birth is not plausible")
        return value


class Nominee(BaseModel):
    """Who receives the payout of a life policy."""

    full_name: str = Field(min_length=2, max_length=120)
    relationship: Literal["spouse", "child", "parent", "sibling", "other"]


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_slug: str = Field(pattern=r"^[a-z0-9-]{3,100}$")
    # The quote inputs, exactly as catalogue-service expects them. catalogue validates and
    # prices them; we never accept a price from the client.
    quote: dict[str, Any] = Field(min_length=1, max_length=10)
    proposer: Proposer
    nominee: Nominee | None = None
    vehicle_registration_number: str | None = Field(default=None, pattern=r"^[A-Z0-9]{6,12}$")


class PriceLine(BaseModel):
    label: str
    amount_paise: int
    amount_display: str


class ProductSnapshot(BaseModel):
    slug: str
    name: str
    insurer_name: str
    category: str
    plan_type: str


class PriceOut(BaseModel):
    lines: list[PriceLine]
    gst_paise: int
    total_paise: int
    total_display: str


class PaymentInfo(BaseModel):
    intent_id: str | None
    attempts: int


class PolicyInfo(BaseModel):
    number: str
    cover_start: date
    cover_end: date
    free_look_until: date | None


class HistoryItem(BaseModel):
    status: str
    note: str
    at: datetime


class OrderOut(BaseModel):
    id: str
    order_ref: str
    status: str
    status_label: str
    next_action: str
    product: ProductSnapshot
    price: PriceOut
    proposer_name: str
    payment: PaymentInfo
    policy: PolicyInfo | None
    refunded_paise: int
    can_cancel: bool
    can_retry_payment: bool
    history: list[HistoryItem]
    created_at: datetime


class OrderListItem(BaseModel):
    id: str
    order_ref: str
    status: str
    status_label: str
    product_name: str
    total_display: str
    policy_number: str | None
    created_at: datetime


# ------------------------------------------------------------------------- admin (back office)
class AdminOrderItem(OrderListItem):
    """One row of the back-office order table: the customer columns plus who bought it."""

    user_id: int
    buyer_name: str | None
    buyer_email: str | None
    insurer_name: str
    category: str
    total_premium_paise: int
    refunded_paise: int


class AdminOrderOut(OrderOut):
    user_id: int
    buyer_name: str | None
    buyer_email: str | None


class DayStat(BaseModel):
    date: date
    orders: int
    revenue_paise: int


class OrderStats(BaseModel):
    orders_total: int
    by_status: dict[str, int]
    policies_issued: int
    revenue_paise: int  # premiums collected (orders that were paid)
    refunded_paise: int
    net_revenue_paise: int
    last_7_days: list[DayStat]


class PolicySnapshot(BaseModel):
    """What another service (claims) needs to check a claim against a policy. Internal only."""

    order_id: str
    user_id: int
    status: str
    category: str
    plan_type: str
    product_slug: str
    product_name: str
    insurer_name: str
    policy_number: str | None
    cover_start: date | None
    cover_end: date | None
    # Health: sum insured. Motor: IDV (insured declared value). Term: cover amount.
    sum_insured_paise: int | None
    vehicle_registration_number: str | None
    proposer_name: str
    proposer_date_of_birth: date | None
    buyer_name: str | None
    buyer_email: str | None
    total_premium_paise: int
