"""Application factory for claims-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8010 --reload
"""

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError

from app.api.deps import require_internal_key
from app.api.v1 import admin, claims
from app.clients.services import CatalogueClient, Clients, OrderClient
from app.config import Settings, get_settings
from app.database import SessionLocal, engine
from app.ports import ChatModel
from app.services.runner import AssessmentRunner
from insurewise_common.errors import error_body
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.http_clients import build_sync_client
from insurewise_common.logging_setup import configure_logging
from insurewise_common.notifications import NotificationClient


def build_model(settings: Settings) -> ChatModel | None:
    """The Foundry chat model when configured; None makes assessments rules-only."""
    if not settings.llm_enabled:
        return None
    from app.adapters.foundry import FoundryChatModel  # imports the openai SDK only when used

    return FoundryChatModel(settings)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        key = settings.internal_api_key.get_secret_value()
        timeout = httpx.Timeout(5.0, connect=1.0)
        orders_http = build_sync_client(settings.order_service_url, key, timeout=timeout)
        catalogue_http = build_sync_client(settings.catalogue_service_url, key, timeout=timeout)
        app.state.clients = Clients(
            orders=OrderClient(orders_http), catalogue=CatalogueClient(catalogue_http)
        )
        app.state.notifier = NotificationClient(settings.notification_service_url, key)
        app.state.runner = AssessmentRunner(
            SessionLocal, build_model(settings), app.state.clients.catalogue, settings
        )
        # Claims left mid-assessment by a stopped process: re-run them without delaying start-up.
        threading.Thread(target=app.state.runner.recover_stuck, daemon=True).start()
        try:
            yield
        finally:
            orders_http.close()
            catalogue_http.close()
            app.state.notifier.close()

    app = FastAPI(
        title="InsureWise claims-service",
        version="1.0.0",
        description="Health and motor claims: proofs, AI assessment, human decision.",
        lifespan=lifespan,
    )
    install_common(app)

    @app.exception_handler(StaleDataError)
    async def concurrent_update(request: Request, exc: StaleDataError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=error_body(
                "CONCURRENT_UPDATE",
                "This claim was just updated by someone else. Refresh and try again.",
                None,
                getattr(request.state, "request_id", None),
            ),
        )

    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(admin.router)  # before claims.router: fixed paths first
    api_v1.include_router(claims.router)
    app.include_router(api_v1)
    return app


app = create_app()
