"""Reusable dependencies for coverage-advisor-service."""

from fastapi import Request

from app.clients.catalogue import CatalogueClient
from app.config import Settings, get_settings
from insurewise_common.circuit_breaker import CircuitBreaker
from insurewise_common.fastapi_support import current_user_dependency, internal_key_guard


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    return get_settings()


def catalogue_client(request: Request) -> CatalogueClient:
    """The client created once at start-up (see main.lifespan). Tests override this."""
    return request.app.state.catalogue


def catalogue_breaker(request: Request) -> CircuitBreaker:
    return request.app.state.catalogue_breaker


require_internal_key = internal_key_guard(_key)
require_user = current_user_dependency(_key)
optional_user = current_user_dependency(_key, required=False)
