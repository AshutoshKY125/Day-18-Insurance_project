"""Advisor endpoints (reached through the gateway at ``/api/v1/advisor/...``)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import (
    catalogue_breaker,
    catalogue_client,
    optional_user,
    require_user,
    settings_dep,
)
from app.clients.catalogue import CatalogueClient
from app.config import Settings
from app.database import get_db
from app.domain.assumptions import as_public_dict
from app.schemas import CoveragePlan, PlanListItem, ProfileIn
from app.services import advice as service
from insurewise_common.circuit_breaker import CircuitBreaker
from insurewise_common.pagination import Page, PageParams
from insurewise_common.security import CurrentUser

router = APIRouter(prefix="/advisor", tags=["advisor"])

DbDep = Annotated[Session, Depends(get_db)]


@router.post(
    "/plans",
    response_model=CoveragePlan,
    summary="How much insurance do I need? Returns a plain-language plan",
    responses={201: {"description": "Plan computed and saved (logged in)"}},
)
async def create_plan(
    profile: ProfileIn,
    response: Response,
    db: DbDep,
    settings: Annotated[Settings, Depends(settings_dep)],
    catalogue: Annotated[CatalogueClient, Depends(catalogue_client)],
    breaker: Annotated[CircuitBreaker, Depends(catalogue_breaker)],
    user: Annotated[CurrentUser | None, Depends(optional_user)],
    suggestions: Annotated[bool, Query(description="Also suggest priced products")] = True,
) -> CoveragePlan:
    """``async def`` because it awaits network calls to catalogue-service. The planning
    maths takes microseconds, so it is fine to run it directly on the event loop."""
    plan = service.create_plan(profile)
    if suggestions:
        plan = await service.with_suggestions(
            plan, profile, catalogue, settings.suggestions_timeout_seconds, breaker
        )
    if user is None:
        return plan
    # The database driver is synchronous (blocking). Calling it directly inside an async
    # function would freeze the event loop; run_in_threadpool moves it to a worker thread.
    saved = await run_in_threadpool(service.save, db, user.id, profile, plan)
    response.status_code = status.HTTP_201_CREATED
    return saved


@router.get("/plans", response_model=Page[PlanListItem], summary="My saved plans")
def list_plans(
    db: DbDep,
    user: Annotated[CurrentUser, Depends(require_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[PlanListItem]:
    return service.list_for_user(db, user.id, PageParams(page=page, page_size=page_size))


@router.get("/plans/{plan_id}", response_model=CoveragePlan, summary="One saved plan")
def get_plan(
    plan_id: str, db: DbDep, user: Annotated[CurrentUser, Depends(require_user)]
) -> CoveragePlan:
    return service.get_for_user(db, user.id, plan_id)


@router.delete("/plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a plan")
def delete_plan(
    plan_id: str, db: DbDep, user: Annotated[CurrentUser, Depends(require_user)]
) -> Response:
    service.delete_for_user(db, user.id, plan_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/assumptions", summary="Every assumption behind the numbers")
def assumptions(response: Response) -> dict:
    response.headers["Cache-Control"] = "public, max-age=3600"
    return as_public_dict()
