"""Application factory for order-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8006 --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError

from app.api.deps import require_internal_key
from app.api.v1 import admin, internal, orders
from app.clients.services import AuthClient, CatalogueClient, Clients, PaymentClient
from app.config import get_settings
from app.database import engine
from insurewise_common.errors import error_body
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.http_clients import build_sync_client
from insurewise_common.logging_setup import configure_logging
from insurewise_common.notifications import NotificationClient


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        key = settings.internal_api_key.get_secret_value()
        timeout = httpx.Timeout(5.0, connect=1.0)
        https = [
            build_sync_client(url, key, timeout=timeout)
            for url in (
                settings.catalogue_service_url,
                settings.auth_service_url,
                settings.payment_service_url,
            )
        ]
        app.state.clients = Clients(
            catalogue=CatalogueClient(https[0]),
            auth=AuthClient(https[1]),
            payments=PaymentClient(https[2]),
        )
        app.state.notifier = NotificationClient(settings.notification_service_url, key)
        try:
            yield
        finally:
            for http in https:
                http.close()
            app.state.notifier.close()

    app = FastAPI(
        title="InsureWise order-service",
        version="1.0.0",
        description="Orders, payments orchestration and policy issuance.",
        lifespan=lifespan,
    )
    install_common(app)

    @app.exception_handler(StaleDataError)
    async def concurrent_update(request: Request, exc: StaleDataError) -> JSONResponse:
        # Optimistic lock lost: someone else changed this order between our read and write.
        return JSONResponse(
            status_code=409,
            content=error_body(
                "CONCURRENT_UPDATE",
                "This order was just updated by another action. Refresh and try again.",
                None,
                getattr(request.state, "request_id", None),
            ),
        )

    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(admin.router)  # before orders.router: fixed paths first
    api_v1.include_router(orders.router)
    api_v1.include_router(internal.router)
    app.include_router(api_v1)
    # The webhook is authenticated by its HMAC signature instead of the internal key.
    app.include_router(orders.webhook_router, prefix="/api/v1")
    return app


app = create_app()
