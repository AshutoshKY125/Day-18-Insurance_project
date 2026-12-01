"""ORM model: a plan saved by a logged-in user.

The questionnaire contains sensitive financial data (income, loans, savings), so plans
are stored only for logged-in users who ask for it, addressed by a random UUID, readable
only by their owner, and deletable.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


def _new_public_id() -> str:
    return str(uuid.uuid4())


class SavedPlan(Base):
    __tablename__ = "saved_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(36), unique=True, index=True, default=_new_public_id
    )
    user_id: Mapped[int] = mapped_column(index=True)
    headline: Mapped[str] = mapped_column(String(300))
    life_cover_paise: Mapped[int] = mapped_column(BigInteger)
    health_cover_paise: Mapped[int] = mapped_column(BigInteger)
    assumptions_version: Mapped[str] = mapped_column(String(20))
    profile: Mapped[dict[str, Any]] = mapped_column(JSON)  # the answers, to re-run later
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)  # the result as shown to the user
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
