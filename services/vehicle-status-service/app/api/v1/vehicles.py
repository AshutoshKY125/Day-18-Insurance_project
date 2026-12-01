"""Vehicle endpoints as a Flask Blueprint (reached via the gateway at ``/api/v1/vehicles``).

A Blueprint is Flask's way to group routes, much like FastAPI's ``APIRouter``.
"""

from flask import Blueprint, request

from app.config import get_settings
from app.database import db_session
from app.services import lookup
from insurewise_common.clock import today_ist
from insurewise_common.headers import INTERNAL_KEY_HEADER
from insurewise_common.security import verify_internal_key

bp = Blueprint("vehicles_v1", __name__, url_prefix="/api/v1/vehicles")


@bp.before_request
def require_internal_key() -> None:
    """Runs before EVERY route in this blueprint: the Flask equivalent of FastAPI's
    ``APIRouter(dependencies=[...])``. Raising here stops the request before the view."""
    verify_internal_key(
        request.headers.get(INTERNAL_KEY_HEADER),
        get_settings().internal_api_key.get_secret_value(),
    )


@bp.get("/<string:registration_number>/insurance-status")
def insurance_status(registration_number: str):
    """Insurance status of one vehicle. Public (no login), rate-limited at the gateway.

    Returns 200 with the status, 404 VEHICLE_NOT_FOUND, or 422 INVALID_REGISTRATION_NUMBER.
    """
    result = lookup.check_status(
        db_session(),
        registration_number,
        today_ist(),
        expiring_soon_days=get_settings().expiring_soon_days,
    )
    # Returning a dict makes Flask serialise it as JSON with status 200.
    return result.model_dump(mode="json")
