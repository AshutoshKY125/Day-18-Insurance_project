"""ORM model: a saved analysis report (only for logged-in users who choose to upload).

Privacy by design: the uploaded PDF is stored ONLY when a logged-in user ticks "keep a
copy" (then in blob storage, never in this database, and erased with the report). Otherwise
only the findings (which quote short excerpts) and a SHA-256 fingerprint are kept. A
fingerprint lets us spot duplicates without keeping the document.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


def _new_public_id() -> str:
    return str(uuid.uuid4())


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Exposed in URLs instead of the sequential id: /analyses/7 invites guessing /analyses/8
    # (an "IDOR" attack). A random UUID cannot be guessed. We STILL check the owner.
    public_id: Mapped[str] = mapped_column(
        String(36), unique=True, index=True, default=_new_public_id
    )
    user_id: Mapped[int] = mapped_column(Integer, index=True)  # auth-service user (no FK: other DB)
    file_name: Mapped[str] = mapped_column(String(120))
    file_sha256: Mapped[str] = mapped_column(String(64), index=True)
    file_size_bytes: Mapped[int]
    page_count: Mapped[int]
    policy_type: Mapped[str] = mapped_column(String(10))
    ruleset_version: Mapped[str] = mapped_column(String(20))
    high_count: Mapped[int]
    medium_count: Mapped[int]
    good_count: Mapped[int]
    report: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Blob name of the kept original ("analyses/<public_id>.pdf"), or None if not kept.
    original_blob: Mapped[str | None] = mapped_column(String(80), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
