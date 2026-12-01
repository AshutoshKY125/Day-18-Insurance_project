"""ORM models: vehicles and the insurance policies recorded against them.

In real life this data would come from the insurance industry's shared records (the
Insurance Information Bureau) and the transport department's VAHAN register. Here it is
synthetic demo data.
"""

from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurewise_common.db import UTCDateTime, utcnow


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stored normalised (upper case, no spaces/hyphens) so lookups are exact matches.
    registration_number: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    vehicle_class: Mapped[str] = mapped_column(String(10))  # "car" | "bike"
    make: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(40))
    fuel_type: Mapped[str] = mapped_column(String(15))
    registration_date: Mapped[date] = mapped_column(Date)
    owner_name: Mapped[str] = mapped_column(String(120))  # never returned unmasked
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    policies: Mapped[list["VehiclePolicy"]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan", order_by="VehiclePolicy.end_date"
    )


class VehiclePolicy(Base):
    """One motor policy period. A vehicle accumulates one per year it was insured."""

    __tablename__ = "vehicle_policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), index=True
    )
    # Insurer name copied in, not a foreign key: insurers belong to catalogue-service,
    # and this service must never depend on another service's database.
    insurer_name: Mapped[str] = mapped_column(String(120))
    policy_number: Mapped[str] = mapped_column(String(40), unique=True)
    policy_type: Mapped[str] = mapped_column(String(20))  # comprehensive | third_party | own_damage
    # Insurance validity is about calendar days in India: DATE, not a timestamp.
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    vehicle: Mapped[Vehicle] = relationship(back_populates="policies")
