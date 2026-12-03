"""ORM models: claims, their proof documents and their history.

Proof files live in blob storage (``claim-documents``); the database keeps each file's blob
name, fingerprint and extracted page text. The text is kept so the assessment can be re-run
and every citation re-checked without downloading the files again.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


def _uuid() -> str:
    return str(uuid.uuid4())


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, default=_uuid)
    claim_ref: Mapped[str | None] = mapped_column(String(20), unique=True)  # CLM-2026-000042
    user_id: Mapped[int] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    version: Mapped[int] = mapped_column(default=1)

    order_id: Mapped[str] = mapped_column(String(36), index=True)
    policy_number: Mapped[str | None] = mapped_column(String(30))
    category: Mapped[str] = mapped_column(String(20))
    claim_type: Mapped[str] = mapped_column(String(30))
    incident_date: Mapped[date] = mapped_column(Date)
    claimed_amount_paise: Mapped[int] = mapped_column(BigInteger)
    description: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Policy facts from order-service at creation time (what the claim was checked against).
    policy: Mapped[dict[str, Any]] = mapped_column(JSON)
    claimant_name: Mapped[str | None] = mapped_column(String(120))
    claimant_email: Mapped[str | None] = mapped_column(String(254))

    # not_started | running | completed | failed | not_configured
    ai_status: Mapped[str] = mapped_column(String(20), default="not_started")
    ai_error: Mapped[str | None] = mapped_column(String(300))
    assessment: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    rule_checks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    recommendation: Mapped[str | None] = mapped_column(String(10), index=True)  # approve|reject
    confidence: Mapped[int | None]  # 0..100

    decision_note: Mapped[str | None] = mapped_column(Text)
    approved_amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    decided_by: Mapped[int | None]
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    documents: Mapped[list["ClaimDocument"]] = relationship(
        back_populates="claim", order_by="ClaimDocument.id", cascade="all, delete-orphan"
    )
    history: Mapped[list["ClaimEvent"]] = relationship(
        back_populates="claim", order_by="ClaimEvent.id", cascade="all, delete-orphan"
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012 - SQLAlchemy reads this


class ClaimDocument(Base):
    __tablename__ = "claim_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, default=_uuid)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(40))
    file_name: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    page_count: Mapped[int]
    blob_name: Mapped[str] = mapped_column(String(120))
    pages: Mapped[list[str]] = mapped_column(JSON)  # extracted text, one entry per page
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    claim: Mapped[Claim] = relationship(back_populates="documents")


class ClaimEvent(Base):
    __tablename__ = "claim_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    claim: Mapped[Claim] = relationship(back_populates="history")
