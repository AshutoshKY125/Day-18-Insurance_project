"""Reusable FastAPI dependencies for this service."""

from functools import lru_cache

from app.config import Settings, get_settings
from insurewise_common.fastapi_support import (
    admin_user_dependency,
    current_user_dependency,
    internal_key_guard,
)
from insurewise_common.notifications import NotificationClient


def _internal_key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    """Settings as a dependency, so tests can swap them via ``app.dependency_overrides``."""
    return get_settings()


@lru_cache
def get_notifier() -> NotificationClient:
    """One shared client, created on first use. Tests replace it with a fake."""
    settings = get_settings()
    return NotificationClient(
        settings.notification_service_url, settings.internal_api_key.get_secret_value()
    )


#: Every /api/v1 route requires the gateway's internal key (defence in depth: even if the
#: service port were exposed by mistake, nobody could bypass the gateway's rate limits).
require_internal_key = internal_key_guard(_internal_key)

#: The logged-in user, as asserted by the gateway.
require_user = current_user_dependency(_internal_key)
require_admin = admin_user_dependency(_internal_key)
