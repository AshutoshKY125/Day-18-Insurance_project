"""Queries for vehicles and their policies."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Vehicle


def get_with_policies(db: Session, registration_number: str) -> Vehicle | None:
    """One vehicle plus all its policies.

    ``selectinload`` fetches the policies with ONE extra query (``WHERE vehicle_id IN (...)``)
    right away, instead of lazily the first time ``vehicle.policies`` is touched.
    """
    stmt = (
        select(Vehicle)
        .where(Vehicle.registration_number == registration_number)
        .options(selectinload(Vehicle.policies))
    )
    return db.scalar(stmt)
