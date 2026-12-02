"""Search, follow-up Q&A and reindex endpoints. Thin: all logic is in app/services."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import Container, get_container
from app.schemas import (
    AskRequest,
    AskResponse,
    ExamplesResponse,
    ReindexResponse,
    SearchRequest,
    SearchResponse,
)
from insurewise_common.errors import DependencyUnavailableError, NotFoundError

router = APIRouter(prefix="/search", tags=["search"])
internal_router = APIRouter(prefix="/internal/search", tags=["internal"])

ContainerDep = Annotated[Container, Depends(get_container)]

EXAMPLES = [
    "Health insurance for my parents under 25k with no co-pay and short waiting period",
    "Family floater with maternity cover and OPD",
    "Car insurance with zero depreciation and engine protection under 20000",
    "Bike insurance with roadside assistance",
    "Term plan with critical illness rider and monthly income payout",
]


def _require_index(container: Container) -> None:
    if not container.store.ready:
        raise DependencyUnavailableError(
            "The search index is still being built. Try again in a few seconds.",
            code="SEARCH_INDEX_NOT_READY",
            headers={"Retry-After": "10"},
        )


@router.post("/policies", response_model=SearchResponse)
def search_policies(body: SearchRequest, container: ContainerDep) -> SearchResponse:
    """Natural-language search; every reason quotes exact brochure lines."""
    _require_index(container)
    return container.search.search(body.query.strip(), body.top)


@router.post("/ask", response_model=AskResponse)
def ask_policy(body: AskRequest, container: ContainerDep) -> AskResponse:
    """Answer a follow-up question strictly from one policy's brochure."""
    _require_index(container)
    brochure = container.store.get(body.product_slug)
    if brochure is None:
        raise NotFoundError("No such policy in the search index.", code="PRODUCT_NOT_FOUND")
    return container.qa.ask(brochure, body.question.strip())


@router.get("/examples", response_model=ExamplesResponse)
def examples() -> ExamplesResponse:
    return ExamplesResponse(examples=EXAMPLES)


@internal_router.post("/reindex", response_model=ReindexResponse)
def reindex(container: ContainerDep) -> ReindexResponse:
    """Re-read brochures from catalogue-service (run after catalogue data changes)."""
    report = container.reindex()
    return ReindexResponse(
        total=report.total,
        indexed=report.indexed,
        unchanged=report.unchanged,
        removed=report.removed,
        chunks=container.index.count(),
    )
