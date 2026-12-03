"""Application factory for kyc-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8011 --reload
"""

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError

from app.api.deps import get_blob_store, require_internal_key
from app.api.v1 import admin, kyc
from app.config import Settings, get_settings
from app.database import SessionLocal, engine
from app.services.runner import VerificationRunner
from app.services.verification import VisionModel
from insurewise_common.errors import error_body
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.logging_setup import configure_logging


def build_model(settings: Settings) -> VisionModel | None:
    """The Foundry vision model when configured; None sends everything to manual review."""
    if not settings.llm_enabled:
        return None
    from app.adapters.foundry import FoundryVisionModel  # imports the openai SDK only when used

    return FoundryVisionModel(settings)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.runner = VerificationRunner(
            SessionLocal, build_model(settings), get_blob_store(), settings
        )
        threading.Thread(target=app.state.runner.recover_stuck, daemon=True).start()
        yield

    app = FastAPI(
        title="InsureWise kyc-service",
        version="1.0.0",
        description="e-KYC: personal details, ID photo, live selfie, AI-assisted verification.",
        lifespan=lifespan,
    )
    install_common(app)

    @app.exception_handler(StaleDataError)
    async def concurrent_update(request: Request, exc: StaleDataError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=error_body(
                "CONCURRENT_UPDATE",
                "This application was just updated by someone else. Refresh and try again.",
                None,
                getattr(request.state, "request_id", None),
            ),
        )

    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(admin.router)  # before kyc.router: fixed paths first
    api_v1.include_router(kyc.router)
    app.include_router(api_v1)
    return app


app = create_app()
