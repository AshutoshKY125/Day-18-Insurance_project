"""Reusable dependencies for payment-service."""

from typing import Annotated

import httpx
from fastapi import Header, Request

from app.config import Settings, get_settings
from insurewise_common.fastapi_support import (
    admin_user_dependency,
    current_user_dependency,
    internal_key_guard,
)
from insurewise_common.headers import IDEMPOTENCY_KEY_HEADER
from insurewise_common.notifications import NotificationClient


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    return get_settings()


def webhook_http(request: Request) -> httpx.Client:
    return request.app.state.webhook_http


def notifier(request: Request) -> NotificationClient:
    return request.app.state.notifier


def idempotency_key(
    key: Annotated[str, Header(alias=IDEMPOTENCY_KEY_HEADER, min_length=8, max_length=100)],
) -> str:
    """Required header on every money-moving write. Missing -> 422 from FastAPI."""
    return key


require_internal_key = internal_key_guard(_key)
require_user = current_user_dependency(_key)
require_admin = admin_user_dependency(_key)
