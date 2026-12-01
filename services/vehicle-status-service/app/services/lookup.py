"""Use case: look up a vehicle's insurance status. No Flask imports here."""

import logging
from datetime import date

from sqlalchemy.orm import Session

from app.domain import registration
from app.domain.status import InsuranceStatus, evaluate
from app.repositories import vehicles as repo
from app.schemas import InsuranceStatusResponse, PolicyInfo, VehicleInfo
from insurewise_common.clock import utcnow
from insurewise_common.errors import NotFoundError

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    InsuranceStatus.ACTIVE: "Insured",
    InsuranceStatus.EXPIRING_SOON: "Expiring soon",
    InsuranceStatus.EXPIRED: "Expired",
    InsuranceStatus.NOT_INSURED: "No insurance found",
}

DISCLAIMER = (
    "Demo data for learning purposes. Not connected to the government VAHAN register or "
    "the Insurance Information Bureau."
)


def mask_name(full_name: str) -> str:
    """``Rahul Sharma`` -> ``R*** S***``. Fixed-length stars don't reveal name lengths."""
    return " ".join(f"{part[0]}***" for part in full_name.split() if part) or "***"


def mask_policy_number(policy_number: str) -> str:
    """``SGI/MOT/2026/004512`` -> ``SGI****4512``."""
    if len(policy_number) <= 7:
        return "****"
    return f"{policy_number[:3]}****{policy_number[-4:]}"


def check_status(
    db: Session, raw_registration: str, today: date, *, expiring_soon_days: int
) -> InsuranceStatusResponse:
    reg = registration.parse(raw_registration)  # 422 if malformed
    vehicle = repo.get_with_policies(db, reg.number)
    if vehicle is None:
        logger.info(
            "vehicle not found", extra={"registration": registration.mask_for_logs(reg.number)}
        )
        raise NotFoundError(
            "We have no record of this vehicle. Check the number and try again.",
            code="VEHICLE_NOT_FOUND",
        )

    result = evaluate(vehicle.policies, today, expiring_soon_days=expiring_soon_days)
    logger.info(
        "status checked",
        extra={"registration": registration.mask_for_logs(reg.number), "status": result.status},
    )

    policy_info = None
    if result.policy is not None:
        p = result.policy
        policy_info = PolicyInfo(
            insurer=p.insurer_name,
            policy_type=p.policy_type,
            policy_number=mask_policy_number(p.policy_number),
            valid_from=p.start_date,
            valid_until=p.end_date,
        )

    return InsuranceStatusResponse(
        registration_number=reg.number,
        status=result.status,
        status_label=STATUS_LABELS[result.status],
        message=result.message,
        advice=result.advice,
        vehicle=VehicleInfo(
            registration_number=reg.number,
            vehicle_class=vehicle.vehicle_class,
            make=vehicle.make,
            model=vehicle.model,
            fuel_type=vehicle.fuel_type,
            registration_year=vehicle.registration_date.year,
            state=reg.state,
            rto=reg.rto,
            owner=mask_name(vehicle.owner_name),
        ),
        policy=policy_info,
        days_remaining=result.days_remaining,
        days_since_expiry=result.days_since_expiry,
        renewed=result.renewed,
        next_policy_start=result.next_policy_start,
        checked_on=today,
        checked_at=utcnow(),
        disclaimer=DISCLAIMER,
    )
