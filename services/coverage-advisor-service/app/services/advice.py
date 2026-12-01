"""Advisor use cases: build a plan, enrich it with products, save/list/get/delete plans."""

import asyncio
import logging

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients.catalogue import CatalogueClient
from app.domain.planner import build_plan
from app.models import SavedPlan
from app.schemas import CoveragePlan, PlanListItem, ProfileIn, Suggestions
from insurewise_common.circuit_breaker import CircuitBreaker
from insurewise_common.errors import NotFoundError
from insurewise_common.pagination import Page, PageParams

logger = logging.getLogger(__name__)

UNAVAILABLE_NOTE = (
    "Product suggestions are temporarily unavailable. Your plan above is complete; "
    "you can browse products in the catalogue."
)


async def with_suggestions(
    plan: CoveragePlan,
    profile: ProfileIn,
    client: CatalogueClient,
    timeout_seconds: float,
    breaker: CircuitBreaker | None = None,
) -> CoveragePlan:
    """Add priced product suggestions, or degrade gracefully if catalogue-service fails.

    The plan is the valuable part and needs no other service. Suggestions are a bonus:
    if catalogue-service is down or slow, the user still gets the plan, with a note,
    instead of an error page. This is *graceful degradation*.

    The circuit breaker makes the degradation FAST: once catalogue-service has failed a
    few times, we stop calling it for a while instead of making every user wait seconds
    for a connection that will be refused anyway.
    """
    breaker = breaker or CircuitBreaker()
    if not breaker.allow():
        unavailable = Suggestions(available=False, note=UNAVAILABLE_NOTE)
        return plan.model_copy(update={"suggestions": unavailable})
    try:
        life, health = await asyncio.wait_for(
            asyncio.gather(
                client.suggest_term(profile, plan.life),
                client.suggest_health(profile, plan.health),
            ),
            timeout=timeout_seconds,  # one budget for ALL calls, not per call
        )
    except (httpx.HTTPError, TimeoutError, KeyError, ValueError) as exc:
        breaker.record_failure()
        logger.warning(
            "product suggestions unavailable",
            extra={"error": type(exc).__name__, "breaker": breaker.state},
        )
        suggestions = Suggestions(available=False, note=UNAVAILABLE_NOTE)
    else:
        breaker.record_success()
        note = None if (life or health) else "No catalogue products matched your plan exactly."
        suggestions = Suggestions(available=True, note=note, life=life, health=health)
    return plan.model_copy(update={"suggestions": suggestions})


def create_plan(profile: ProfileIn) -> CoveragePlan:
    return build_plan(profile)


def save(db: Session, user_id: int, profile: ProfileIn, plan: CoveragePlan) -> CoveragePlan:
    row = SavedPlan(
        user_id=user_id,
        headline=plan.headline,
        life_cover_paise=plan.life.recommended_cover_paise,
        health_cover_paise=plan.health.family_cover_paise,
        assumptions_version=plan.assumptions_version,
        profile=profile.model_dump(mode="json"),
        plan={},
    )
    db.add(row)
    db.flush()
    saved = plan.model_copy(update={"id": row.public_id, "saved": True})
    row.plan = saved.model_dump(mode="json")
    db.commit()
    return saved


def list_for_user(db: Session, user_id: int, page: PageParams) -> Page[PlanListItem]:
    base = select(SavedPlan).where(SavedPlan.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(SavedPlan.created_at.desc(), SavedPlan.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        PlanListItem(
            id=r.public_id,
            headline=r.headline,
            life_cover_paise=r.life_cover_paise,
            health_cover_paise=r.health_cover_paise,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return Page[PlanListItem](items=items, total=total, page=page.page, page_size=page.page_size)


def _owned(db: Session, user_id: int, public_id: str) -> SavedPlan:
    row = db.scalar(select(SavedPlan).where(SavedPlan.public_id == public_id))
    if row is None or row.user_id != user_id:
        raise NotFoundError("Plan not found.", code="PLAN_NOT_FOUND")
    return row


def get_for_user(db: Session, user_id: int, public_id: str) -> CoveragePlan:
    return CoveragePlan.model_validate(_owned(db, user_id, public_id).plan)


def delete_for_user(db: Session, user_id: int, public_id: str) -> None:
    db.delete(_owned(db, user_id, public_id))
    db.commit()
