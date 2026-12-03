"""Reusable dependencies for claims-service."""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import BackgroundTasks, Depends, Request, Response

from app.clients.services import Clients
from app.config import Settings, get_settings
from app.services.runner import AssessmentRunner
from insurewise_common.blob import BlobStore, build_blob_store
from insurewise_common.fastapi_support import (
    admin_user_dependency,
    current_user_dependency,
    internal_key_guard,
)
from insurewise_common.headers import attachment_disposition
from insurewise_common.notifications import NotificationClient


def _key() -> str:
    return get_settings().internal_api_key.get_secret_value()


def settings_dep() -> Settings:
    return get_settings()


def clients(request: Request) -> Clients:
    return request.app.state.clients


def runner(request: Request) -> AssessmentRunner:
    return request.app.state.runner


def notifier(request: Request) -> NotificationClient:
    return request.app.state.notifier


def notify_later(
    background: BackgroundTasks, client: Annotated[NotificationClient, Depends(notifier)]
) -> Callable[..., None]:
    """``notify(template, **kwargs)`` that sends AFTER the response (never fails a request)."""

    def notify(template: str, **kwargs) -> None:
        background.add_task(client.send, template, **kwargs)

    return notify


@lru_cache
def get_blob_store() -> BlobStore | None:
    settings = get_settings()
    return build_blob_store(
        settings.azure_storage_connection_string.get_secret_value(), settings.blob_container
    )


def pdf_response(file_name: str, data: bytes) -> Response:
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
