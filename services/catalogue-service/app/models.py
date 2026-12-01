"""ORM models: insurers and their products."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


class Insurer(Base):
    __tablename__ = "insurers"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    short_name: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))  # InsurerKind
    founded_year: Mapped[int] = mapped_column(SmallInteger)
    # Basis points (9712 = 97.12%): integers, so no float rounding in comparisons.
    claim_settlement_ratio_bps: Mapped[int] = mapped_column(SmallInteger)
    network_hospitals: Mapped[int | None]
    network_garages: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    products: Mapped[list["Product"]] = relationship(back_populates="insurer")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    insurer_id: Mapped[int] = mapped_column(ForeignKey("insurers.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(20), index=True)  # Category
    plan_type: Mapped[str] = mapped_column(String(30))  # PlanType
    description: Mapped[str] = mapped_column(Text)

    # Pricing input whose unit depends on the category (see app/services/pricing.py):
    #   health / term_life -> paise per Rs 1 lakh of cover per year (reference profile)
    #   motor              -> own-damage rate in basis points of the vehicle's IDV
    base_rate: Mapped[int]

    # BigInteger: Rs 10 crore = 10,000,000,000 paise, far beyond a 32-bit INTEGER (2.1 bn).
    # SQLite does not care, but PostgreSQL's INTEGER would overflow.
    min_cover_paise: Mapped[int] = mapped_column(BigInteger)
    max_cover_paise: Mapped[int] = mapped_column(BigInteger)
    min_entry_age: Mapped[int | None] = mapped_column(SmallInteger)
    max_entry_age: Mapped[int | None] = mapped_column(SmallInteger)

    # Category-specific features, validated by app/domain/features.py on write and read.
    features: Mapped[dict[str, Any]] = mapped_column(JSON)

    # Price for a standard reference customer, stored so lists can sort/filter by price in
    # SQL. Recomputed whenever pricing inputs change (denormalised on purpose).
    indicative_premium_paise: Mapped[int] = mapped_column(BigInteger, index=True)
    rating_x10: Mapped[int] = mapped_column(SmallInteger)  # 42 = 4.2 stars
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    insurer: Mapped[Insurer] = relationship(back_populates="products")
