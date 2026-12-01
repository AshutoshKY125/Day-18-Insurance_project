"""Application factory for policy-analyzer-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8003 --reload
"""

from fastapi import APIRouter, Depends, FastAPI

from app.api.deps import require_internal_key
from app.api.v1 import analyzer
from app.config import get_settings
from app.database import engine
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.logging_setup import configure_logging


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    app = FastAPI(
        title="InsureWise policy-analyzer-service",
        version="1.0.0",
        description=(
            "Upload a health or motor policy PDF; get its critical clauses in plain language."
        ),
    )
    install_common(app)
    app.include_router(
        build_health_router(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(analyzer.router)
    app.include_router(api_v1)
    return app


app = create_app()
