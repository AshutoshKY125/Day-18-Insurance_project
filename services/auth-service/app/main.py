"""Application factory for auth-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8001 --reload
"""

from fastapi import APIRouter, Depends, FastAPI

from app.api.deps import require_internal_key
from app.api.v1 import admin, auth, internal
from app.config import get_settings
from app.database import engine
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.logging_setup import configure_logging


def create_app() -> FastAPI:
    """Build and wire the FastAPI application.

    A factory (instead of a module-level ``app = FastAPI()`` with routes attached at
    import time) makes the wiring explicit and lets tests build a fresh app.
    """
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    app = FastAPI(
        title="InsureWise auth-service",
        version="1.0.0",
        description="Registration, login and token issuing. Reached through the API gateway.",
    )
    install_common(app)

    # Health probes stay outside /api/v1 and need no key: Docker must reach them.
    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )

    # Every versioned route requires the internal key (see app/api/deps.py).
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(admin.router)  # before auth.router: fixed paths first
    api_v1.include_router(auth.router)
    api_v1.include_router(internal.router)
    app.include_router(api_v1)
    return app


app = create_app()
