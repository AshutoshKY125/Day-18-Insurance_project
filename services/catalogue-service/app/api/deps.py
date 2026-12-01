"""Reusable dependencies for catalogue-service."""

from app.config import Settings, get_settings
from insurewise_common.fastapi_support import internal_key_guard


def settings_dep() -> Settings:
    return get_settings()


require_internal_key = internal_key_guard(
    lambda: get_settings().internal_api_key.get_secret_value()
)
