"""ORM models: KYC applications, their images and an append-only audit log.

Images live in blob storage (``kyc-documents``); the database keeps each image's blob name,
fingerprint and local quality metrics. The audit log records who did what and when, which
regulators expect for every identity decision.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


def _uuid() -> str:
    return str(uuid.uuid4())


class KycApplication(Base):
    __tablename__ = "kyc_applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, default=_uuid)
    ref: Mapped[str | None] = mapped_column(String(20), unique=True)  # KYC-2026-000001
    user_id: Mapped[int] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    version: Mapped[int] = mapped_column(default=1)

    full_name: Mapped[str] = mapped_column(String(120))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(10))
    mobile: Mapped[str] = mapped_column(String(10))
    address_line: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(60))
    pincode: Mapped[str] = mapped_column(String(6))
    id_type: Mapped[str] = mapped_column(String(20))
    id_number_masked: Mapped[str] = mapped_column(String(20))  # XXXXXXXX9012
    id_number_hash: Mapped[str] = mapped_column(String(64), index=True)  # HMAC, never reversible
    consent_at: Mapped[datetime] = mapped_column(UTCDateTime)

    challenge_code: Mapped[str | None] = mapped_column(String(30))
    challenge_issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    # not_started | running | completed | failed | not_configured
    ai_status: Mapped[str] = mapped_column(String(20), default="not_started")
    ai_error: Mapped[str | None] = mapped_column(String(300))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # AI output + checks + decision
    risk_score: Mapped[int | None]  # 0 (clean) .. 100 (many problems)
    decision_reasons: Mapped[list[str] | None] = mapped_column(JSON)
    decided_by: Mapped[str | None] = mapped_column(String(20))  # "system" or "admin:<id>"
    review_note: Mapped[str | None] = mapped_column(Text)

    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    files: Mapped[list["KycFile"]] = relationship(
        back_populates="application", order_by="KycFile.id", cascade="all, delete-orphan"
    )
    audit: Mapped[list["KycAuditEvent"]] = relationship(
        back_populates="application", order_by="KycAuditEvent.id", cascade="all, delete-orphan"
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012 - SQLAlchemy reads this


class KycFile(Base):
    __tablename__ = "kyc_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("kyc_applications.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))  # id_front | id_back | selfie
    blob_name: Mapped[str] = mapped_column(String(120))
    content_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    quality: Mapped[dict[str, Any]] = mapped_column(JSON)  # brightness, glare, sharpness
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    application: Mapped[KycApplication] = relationship(back_populates="files")


class KycAuditEvent(Base):
    """Append-only: rows are added, never updated or deleted (except with the application)."""

    __tablename__ = "kyc_audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("kyc_applications.id", ondelete="CASCADE"), index=True
    )
    actor: Mapped[str] = mapped_column(String(20))  # customer | system | ai | admin:<id>
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(String(400))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    application: Mapped[KycApplication] = relationship(back_populates="audit")
