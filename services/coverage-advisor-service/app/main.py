"""Application factory for coverage-advisor-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8005 --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI

from app.api.deps import require_internal_key
from app.api.v1 import advisor
from app.clients.catalogue import CatalogueClient
from app.config import get_settings
from app.database import engine
from insurewise_common.circuit_breaker import CircuitBreaker
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.http_clients import build_async_client
from insurewise_common.logging_setup import configure_logging


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One pooled client for the whole process: keep-alive connections are reused
        # across requests. Per-call timeout 3 s; the whole suggestion step has its own budget.
        http = build_async_client(
            settings.catalogue_service_url,
            settings.internal_api_key.get_secret_value(),
            timeout=httpx.Timeout(3.0, connect=1.0),
        )
        app.state.catalogue = CatalogueClient(http, settings.suggestions_per_category)
        # One breaker per process, shared by all requests (that is what makes it useful).
        app.state.catalogue_breaker = CircuitBreaker(
            failure_threshold=settings.breaker_failure_threshold,
            reset_timeout_seconds=settings.breaker_reset_seconds,
        )
        try:
            yield
        finally:
            await http.aclose()

    app = FastAPI(
        title="InsureWise coverage-advisor-service",
        version="1.0.0",
        description=(
            "How much insurance do you actually need? Plain answers, published assumptions."
        ),
        lifespan=lifespan,
    )
    install_common(app)
    # Readiness checks only OUR database. catalogue-service being down must not take the
    # advisor out of service: plans work without it (graceful degradation).
    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(advisor.router)
    app.include_router(api_v1)
    return app


app = create_app()
