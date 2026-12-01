"""Response models. Flask doesn't use them automatically (FastAPI would): the view calls
``model_dump(mode="json")`` explicitly, which still guarantees the response shape."""

from datetime import date, datetime

from pydantic import BaseModel

from app.domain.status import InsuranceStatus


class VehicleInfo(BaseModel):
    registration_number: str
    vehicle_class: str
    make: str
    model: str
    fuel_type: str
    registration_year: int
    state: str
    rto: str | None
    owner: str  # masked, e.g. "R*** S***"


class PolicyInfo(BaseModel):
    insurer: str
    policy_type: str
    policy_number: str  # masked
    valid_from: date
    valid_until: date


class InsuranceStatusResponse(BaseModel):
    registration_number: str
    status: InsuranceStatus
    status_label: str
    message: str
    advice: list[str]
    vehicle: VehicleInfo
    policy: PolicyInfo | None
    days_remaining: int | None
    days_since_expiry: int | None
    renewed: bool
    next_policy_start: date | None
    checked_on: date  # the Indian calendar date the status was evaluated for
    checked_at: datetime
    disclaimer: str
