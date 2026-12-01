"""Flask blueprints: an internal endpoint for services, and an inbox for users."""

from flask import Blueprint, request

from app.config import get_settings
from app.database import db_session
from app.schemas import NotificationOut, NotificationRequest
from app.services import delivery
from insurewise_common.flask_support import get_current_user
from insurewise_common.headers import INTERNAL_KEY_HEADER
from insurewise_common.security import verify_internal_key


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


# ------------------------------------------------------------------ internal (services)
internal_bp = Blueprint("notifications_internal", __name__, url_prefix="/api/v1/internal")


@internal_bp.before_request
def _require_internal_key() -> None:
    verify_internal_key(request.headers.get(INTERNAL_KEY_HEADER), _key())


@internal_bp.post("/notifications")
def send_notification():
    """202 Accepted for a new message; 200 OK if this dedupe_key was already handled."""
    body = NotificationRequest.model_validate(request.get_json(silent=True) or {})
    settings = get_settings()
    row, created = delivery.deliver(
        db_session(), body, outbox=settings.outbox_dir, mail_from=settings.mail_from
    )
    out = NotificationOut(
        id=row.public_id,
        template=row.template,
        subject=row.subject,
        status=row.status,
        created_at=row.created_at,
        duplicate=not created,
    )
    return out.model_dump(mode="json"), 202 if created else 200


# ---------------------------------------------------------------------- users (gateway)
inbox_bp = Blueprint("notifications_inbox", __name__, url_prefix="/api/v1/notifications")


@inbox_bp.before_request
def _require_gateway() -> None:
    verify_internal_key(request.headers.get(INTERNAL_KEY_HEADER), _key())


@inbox_bp.get("")
def my_inbox():
    """The logged-in user's messages: in this demo, the place to "read your email"."""
    user = get_current_user(_key)
    items = delivery.inbox(db_session(), user.id)
    return {"items": [i.model_dump(mode="json") for i in items]}


@inbox_bp.get("/<string:message_id>")
def my_message(message_id: str):
    user = get_current_user(_key)
    return delivery.message(db_session(), user.id, message_id).model_dump(mode="json")
