"""Reusable dependencies for kyc-service."""

from functools import lru_cache

from fastapi import Request, Response

from app.config import Settings, get_settings
from app.services.runner import VerificationRunner
from insurewise_common.blob import BlobStore, build_blob_store
from insurewise_common.fastapi_support import (
    admin_user_dependency,
    current_user_dependency,
    internal_key_guard,
)


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    return get_settings()


def runner(request: Request) -> VerificationRunner:
    return request.app.state.runner


@lru_cache
def get_blob_store() -> BlobStore | None:
    settings = get_settings()
    return build_blob_store(settings.storage_connection_string, settings.blob_container)


def image_response(data: bytes) -> Response:
    """Identity images: never cached anywhere, never guessed as another type."""
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


require_internal_key = internal_key_guard(_key)
require_user = current_user_dependency(_key)
require_admin = admin_user_dependency(_key)
