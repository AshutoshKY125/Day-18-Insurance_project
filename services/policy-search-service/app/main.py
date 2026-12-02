"""Application factory for policy-search-service.

Run locally:  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8009 --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI

from app.api.v1 import search
from app.config import get_settings
from app.deps import Container, build_container, require_internal_key
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.logging_setup import configure_logging


def create_app(container: Container | None = None) -> FastAPI:
    """``container`` lets tests inject fakes; by default adapters come from settings."""
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if container is None:
            app.state.container = build_container(settings)
            if not app.state.container.store.ready or app.state.container.index.count() == 0:
                app.state.container.reindex_in_background()  # catalogue may still be starting
        yield

    app = FastAPI(
        title="InsureWise policy-search-service",
        version="1.0.0",
        description="Natural-language policy search, brochure evidence and follow-up Q&A (RAG).",
        lifespan=lifespan,
    )
    if container is not None:
        app.state.container = container
    install_common(app)

    def index_check() -> None:
        if not app.state.container.store.ready:
            raise RuntimeError("search index not built yet")

    app.include_router(build_health_router(settings.service_name, {"index": index_check}))
    api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_internal_key)])
    api_v1.include_router(search.router)
    api_v1.include_router(search.internal_router)
    app.include_router(api_v1)
    return app


app = create_app()
