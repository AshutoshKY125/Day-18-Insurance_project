"""Reusable dependencies for order-service."""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import BackgroundTasks, Depends, Header, Request, Response

from app.clients.services import Clients
from app.config import Settings, get_settings
from insurewise_common.blob import BlobStore, build_blob_store
from insurewise_common.fastapi_support import (
    admin_user_dependency,
    current_user_dependency,
    internal_key_guard,
)
from insurewise_common.headers import IDEMPOTENCY_KEY_HEADER, attachment_disposition
from insurewise_common.notifications import NotificationClient


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    return get_settings()


def clients(request: Request) -> Clients:
    return request.app.state.clients


def notifier(request: Request) -> NotificationClient:
    return request.app.state.notifier


def notify_later(
    background: BackgroundTasks, client: Annotated[NotificationClient, Depends(notifier)]
) -> Callable[..., None]:
    """A ``notify(template, **kwargs)`` function that SCHEDULES the email to be sent after
    the response, so the customer never waits for (or is failed by) the email service.

    Depending on ``notifier`` (instead of reading app.state directly) lets tests swap it
    with ``app.dependency_overrides[notifier] = ...``: dependencies compose.
    """

    def notify(template: str, **kwargs) -> None:
        background.add_task(client.send, template, **kwargs)

    return notify


def idempotency_key(
    key: Annotated[str, Header(alias=IDEMPOTENCY_KEY_HEADER, min_length=8, max_length=100)],
) -> str:
    return key


@lru_cache
def get_blob_store() -> BlobStore | None:
    """One storage client per process; None when storage is not configured."""
    settings = get_settings()
    return build_blob_store(
        settings.azure_storage_connection_string.get_secret_value(), settings.blob_container
    )


def pdf_response(file_name: str, data: bytes) -> Response:
    """A PDF download that browsers save under ``file_name`` and never cache publicly."""
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": attachment_disposition(file_name),
            "Cache-Control": "private, no-store",
        },
    )


require_internal_key = internal_key_guard(_key)
require_user = current_user_dependency(_key)
require_admin = admin_user_dependency(_key)
