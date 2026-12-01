"""ORM models: payment intents, refunds, and the webhook outbox."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


def new_id(prefix: str) -> str:
    """Prefixed ids ("pi_...", "re_...", "evt_...") say what they are, like Stripe's."""
    return f"{prefix}_{uuid.uuid4().hex[:24]}"


class PaymentIntent(Base):
    """One attempt to collect one amount for one order.

    Status: requires_payment -> succeeded | failed | canceled; succeeded -> (partially_)refunded
    """

    __tablename__ = "payment_intents"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, default=lambda: new_id("pi")
    )
    # The same Idempotency-Key always returns the same intent, never a second one.
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    order_ref: Mapped[str] = mapped_column(String(40), index=True)
    customer_id: Mapped[int] = mapped_column(index=True)
    customer_name: Mapped[str | None] = mapped_column(String(120))
    receipt_email: Mapped[str | None] = mapped_column(String(254))
    description: Mapped[str] = mapped_column(String(200))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(20), default="requires_payment")
    payment_method: Mapped[str | None] = mapped_column(String(40))
    failure_code: Mapped[str | None] = mapped_column(String(40))
    refunded_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    succeeded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    refunds: Mapped[list["Refund"]] = relationship(back_populates="intent")


class Refund(Base):
    __tablename__ = "refunds"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(40), unique=True, default=lambda: new_id("re"))
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    intent_id: Mapped[int] = mapped_column(ForeignKey("payment_intents.id"), index=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="succeeded")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    intent: Mapped[PaymentIntent] = relationship(back_populates="refunds")


class OutboxEvent(Base):
    """A webhook waiting to be delivered (the transactional outbox).

    Written in the SAME transaction as the payment status change, so the event exists if
    and only if the change was committed. A crash or network failure after the commit can
    delay delivery, but never lose it: the dispatcher keeps retrying pending rows.
    """

    __tablename__ = "outbox_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(40), unique=True, default=lambda: new_id("evt"))
    event_type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(
        String(10), default="pending", index=True
    )  # pending|delivered|dead
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # Lease: whoever is delivering this event "owns" it until this time. Prevents the
    # request thread and the background dispatcher from delivering the same event at
    # once (a race found while testing live; see dispatcher.claim).
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
