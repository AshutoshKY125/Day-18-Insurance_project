"""ORM models: orders, their status history, and processed webhook events."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Date, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


def _uuid() -> str:
    return str(uuid.uuid4())


class Order(Base):
    __tablename__ = "orders"
    # One user can never create two orders with the same Idempotency-Key, even if two
    # identical requests arrive at the same millisecond: the database enforces it.
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_order_idempotency"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, default=_uuid)
    order_ref: Mapped[str | None] = mapped_column(String(20), unique=True)  # ORD-2026-000042
    user_id: Mapped[int] = mapped_column(index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))

    status: Mapped[str] = mapped_column(String(20), index=True)
    # Optimistic locking: every UPDATE says "WHERE version = <the version I read>" and bumps
    # it. If someone else changed the row in between (e.g. a webhook while the user clicks
    # cancel), our update matches 0 rows and SQLAlchemy raises StaleDataError instead of
    # silently overwriting their change.
    version: Mapped[int] = mapped_column(default=1)

    # Snapshot of the product and price AT PURCHASE TIME. If the catalogue later changes
    # the price, this order must still show what the customer actually agreed to pay.
    product_slug: Mapped[str] = mapped_column(String(100))
    product_name: Mapped[str] = mapped_column(String(120))
    insurer_name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(20))
    plan_type: Mapped[str] = mapped_column(String(30))
    quote_request: Mapped[dict[str, Any]] = mapped_column(JSON)
    price_lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    gst_paise: Mapped[int] = mapped_column(BigInteger)
    total_premium_paise: Mapped[int] = mapped_column(BigInteger)

    proposer: Mapped[dict[str, Any]] = mapped_column(JSON)
    nominee: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    vehicle_registration_number: Mapped[str | None] = mapped_column(String(12))
    buyer_name: Mapped[str | None] = mapped_column(String(120))
    buyer_email: Mapped[str | None] = mapped_column(String(254))

    payment_intent_id: Mapped[str | None] = mapped_column(String(40), index=True)
    payment_attempts: Mapped[int] = mapped_column(default=0)

    policy_number: Mapped[str | None] = mapped_column(String(30), unique=True)
    cover_start: Mapped[date | None] = mapped_column(Date)
    cover_end: Mapped[date | None] = mapped_column(Date)
    refunded_paise: Mapped[int] = mapped_column(BigInteger, default=0)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    history: Mapped[list["OrderEvent"]] = relationship(
        back_populates="order", order_by="OrderEvent.id", cascade="all, delete-orphan"
    )

    # SQLAlchemy reads this class attribute to enable optimistic locking on `version`.
    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class OrderEvent(Base):
    """Audit trail: every status change, when, and why. Never updated, only appended."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    order: Mapped[Order] = relationship(back_populates="history")


class ProcessedEvent(Base):
    """Webhook events already handled. Delivery is at-least-once, so duplicates WILL
    arrive; the unique event_id makes processing them a no-op (idempotent consumer)."""

    __tablename__ = "processed_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(40), unique=True)
    event_type: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(40))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
