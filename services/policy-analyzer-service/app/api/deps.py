"""Reusable dependencies for policy-analyzer-service."""

from functools import lru_cache

from app.config import Settings, get_settings
from app.services.analysis import AnalysisGate
from insurewise_common.fastapi_support import current_user_dependency, internal_key_guard


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    return get_settings()


@lru_cache
def get_gate() -> AnalysisGate:
    """One gate per process, shared by all requests (that is the point of a gate)."""
    settings = get_settings()
    return AnalysisGate(settings.max_concurrent_analyses, settings.busy_wait_seconds)


require_internal_key = internal_key_guard(_key)
require_user = current_user_dependency(_key)
optional_user = current_user_dependency(_key, required=False)
