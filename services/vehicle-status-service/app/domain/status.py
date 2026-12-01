"""Insurance-status rules: pure functions over dates, independent of Flask and the database.

The legal background shown to users:
* Section 146 of the Motor Vehicles Act, 1988 makes at least third-party insurance
  compulsory for any vehicle used in a public place.
* Section 196 (as amended in 2019): driving uninsured is punishable with a fine of Rs 2,000
  for a first offence (and/or up to 3 months' imprisonment), Rs 4,000 for a repeat offence.
* A no-claim bonus (NCB) is normally kept only if the policy is renewed within 90 days of
  expiry.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Protocol

NCB_GRACE_DAYS = 90
FIRST_OFFENCE_FINE = "Rs 2,000"
REPEAT_OFFENCE_FINE = "Rs 4,000"


class InsuranceStatus(StrEnum):
    ACTIVE = "active"
    EXPIRING_SOON = "expiring_soon"
    EXPIRED = "expired"
    NOT_INSURED = "not_insured"


class PolicyPeriod(Protocol):
    """What the rules need from a policy (the ORM ``VehiclePolicy`` satisfies it)."""

    policy_type: str
    start_date: date
    end_date: date


@dataclass(frozen=True, slots=True)
class StatusResult:
    status: InsuranceStatus
    policy: PolicyPeriod | None  # the policy the status is about (current or most recent)
    days_remaining: int | None = None
    days_since_expiry: int | None = None
    renewed: bool = False  # a follow-on policy is already in place
    next_policy_start: date | None = None
    message: str = ""
    advice: list[str] = field(default_factory=list)


def _legal_warning() -> str:
    return (
        "Driving without at least third-party insurance is an offence under the Motor "
        f"Vehicles Act, 1988: fine of {FIRST_OFFENCE_FINE} for a first offence, "
        f"{REPEAT_OFFENCE_FINE} if repeated."
    )


def evaluate(
    policies: Sequence[PolicyPeriod], today: date, *, expiring_soon_days: int = 30
) -> StatusResult:
    """Decide a vehicle's insurance status on ``today`` (an Indian calendar date)."""
    current = [p for p in policies if p.start_date <= today <= p.end_date]
    upcoming = sorted((p for p in policies if p.start_date > today), key=lambda p: p.start_date)
    next_start = upcoming[0].start_date if upcoming else None

    if current:
        policy = max(current, key=lambda p: p.end_date)
        days_left = (policy.end_date - today).days
        # Renewed already? A later policy starting no later than the day after this one ends.
        renewed = any(
            p.end_date > policy.end_date and p.start_date <= policy.end_date + timedelta(days=1)
            for p in policies
        )
        advice = []
        if policy.policy_type == "third_party":
            advice.append(
                "This is third-party cover only: it pays for damage you cause to others, "
                "not for repairs to your own vehicle."
            )
        if policy.policy_type == "own_damage":
            advice.append(
                "This policy covers own damage only. Make sure a separate third-party "
                "policy is also active: it is the one the law requires."
            )
        if days_left <= expiring_soon_days and not renewed:
            return StatusResult(
                status=InsuranceStatus.EXPIRING_SOON,
                policy=policy,
                days_remaining=days_left,
                next_policy_start=next_start,
                message=f"Insured, but the policy expires in {days_left} day(s), "
                f"on {policy.end_date:%d %b %Y}.",
                advice=[
                    "Renew before the expiry date to avoid any day without cover and "
                    "to keep your no-claim bonus.",
                    *advice,
                ],
            )
        return StatusResult(
            status=InsuranceStatus.ACTIVE,
            policy=policy,
            days_remaining=days_left,
            renewed=renewed,
            message=f"Insured until {policy.end_date:%d %b %Y} ({days_left} day(s) left)."
            + (" Already renewed for the next period." if renewed else ""),
            advice=advice,
        )

    past = [p for p in policies if p.end_date < today]
    if past:
        policy = max(past, key=lambda p: p.end_date)
        days_since = (today - policy.end_date).days
        advice = [_legal_warning()]
        if days_since <= NCB_GRACE_DAYS:
            advice.append(
                f"Renew within {NCB_GRACE_DAYS - days_since} day(s) to keep your no-claim "
                "bonus discount."
            )
        else:
            advice.append(
                f"More than {NCB_GRACE_DAYS} days have passed, so any no-claim bonus is "
                "usually lost."
            )
        advice.append(
            "After a break in cover, insurers usually inspect the vehicle before "
            "restoring own-damage cover."
        )
        return StatusResult(
            status=InsuranceStatus.EXPIRED,
            policy=policy,
            days_since_expiry=days_since,
            next_policy_start=next_start,
            message=f"NOT insured: the last policy expired {days_since} day(s) ago, "
            f"on {policy.end_date:%d %b %Y}.",
            advice=advice,
        )

    return StatusResult(
        status=InsuranceStatus.NOT_INSURED,
        policy=None,
        next_policy_start=next_start,
        message="No insurance record was found for this vehicle.",
        advice=[
            _legal_warning(),
            "Third-party cover for a car costs a few thousand rupees a year.",
        ],
    )
