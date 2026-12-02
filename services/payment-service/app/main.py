"""Application factory for payment-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8007 --reload
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI
from starlette.concurrency import run_in_threadpool

from app.api.deps import require_internal_key
from app.api.v1 import admin, payments
from app.config import Settings, get_settings
from app.database import SessionLocal, engine
from app.services.dispatcher import dispatch_pending
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.http_clients import build_sync_client
from insurewise_common.logging_setup import configure_logging
from insurewise_common.notifications import NotificationClient

logger = logging.getLogger(__name__)


def _dispatch_once(http: httpx.Client, settings: Settings) -> int:
    with SessionLocal() as db:
        return dispatch_pending(db, http, settings)


async def _dispatcher_loop(app: FastAPI, settings: Settings) -> None:
    """Background task: retry undelivered webhooks forever (until shutdown cancels it)."""
    while True:
        await asyncio.sleep(settings.dispatcher_interval_seconds)
        try:
            # The DB and HTTP calls block, so they run in a worker thread.
            await run_in_threadpool(_dispatch_once, app.state.webhook_http, settings)
        except Exception:  # the loop must survive any single failure
            logger.exception("dispatcher iteration failed")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        key = settings.internal_api_key.get_secret_value()
        app.state.webhook_http = build_sync_client(
            settings.order_service_url, key, timeout=httpx.Timeout(5.0, connect=1.0)
        )
        app.state.notifier = NotificationClient(settings.notification_service_url, key)
        task = asyncio.create_task(_dispatcher_loop(app, settings))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            app.state.webhook_http.close()
            app.state.notifier.close()

    app = FastAPI(
        title="InsureWise payment-service (MOCK gateway)",
        version="1.0.0",
        description="Simulated payments with named test methods. No real money or card data.",
        lifespan=lifespan,
    )
    install_common(app)
    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(admin.router)  # before payments.public: fixed paths first
    api_v1.include_router(payments.public)
    api_v1.include_router(payments.internal)
    app.include_router(api_v1)
    return app


app = create_app()
