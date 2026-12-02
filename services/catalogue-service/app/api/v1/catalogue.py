"""Public catalogue endpoints (reached through the gateway at ``/api/v1/catalogue/...``).

Everything here is public: browsing and comparing insurance must not require an account.
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import settings_dep
from app.config import Settings
from app.database import get_db
from app.domain.enums import Category, PlanType
from app.repositories.catalogue import ProductFilters
from app.schemas import (
    BrochureOut,
    CategoryInfo,
    CompareResponse,
    InsurerOut,
    ProductDetail,
    ProductSort,
    ProductSummary,
    QuoteRequest,
    QuoteResponse,
)
from app.services import catalogue as service
from insurewise_common.pagination import Page, PageParams

router = APIRouter(prefix="/catalogue", tags=["catalogue"])

DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]


def _cacheable(response: Response, settings: Settings) -> None:
    """Let browsers and the gateway cache catalogue reads for a few minutes.

    Products change rarely, and caching turns repeated page views into zero server work.
    "public" = shared caches (CDNs, proxies) may store it too, which is fine because the
    data contains nothing personal.
    """
    response.headers["Cache-Control"] = f"public, max-age={settings.cache_max_age_seconds}"


@router.get("/categories", response_model=list[CategoryInfo], summary="Insurance types explained")
def categories(db: DbDep, response: Response, settings: SettingsDep) -> list[CategoryInfo]:
    _cacheable(response, settings)
    return service.list_categories(db)


@router.get("/insurers", response_model=list[InsurerOut], summary="All insurers")
def insurers(db: DbDep, response: Response, settings: SettingsDep) -> list[InsurerOut]:
    _cacheable(response, settings)
    return service.list_insurers(db)


@router.get("/insurers/{slug}", response_model=InsurerOut, summary="One insurer")
def insurer(slug: str, db: DbDep, response: Response, settings: SettingsDep) -> InsurerOut:
    _cacheable(response, settings)
    return service.get_insurer(db, slug)


@router.get("/products", response_model=Page[ProductSummary], summary="Browse and filter products")
def products(
    db: DbDep,
    response: Response,
    settings: SettingsDep,
    category: Category | None = None,
    insurer: Annotated[str | None, Query(max_length=60, description="Insurer slug")] = None,
    plan_type: PlanType | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=60, description="Search text")] = None,
    max_premium_paise: Annotated[int | None, Query(gt=0)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    sort: ProductSort = ProductSort.PREMIUM_ASC,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[ProductSummary]:
    _cacheable(response, settings)
    filters = ProductFilters(
        category=category,
        insurer_slug=insurer,
        plan_type=plan_type,
        search=q,
        max_premium_paise=max_premium_paise,
        min_rating_x10=round(min_rating * 10) if min_rating is not None else None,
    )
    return service.list_products(db, filters, sort, PageParams(page=page, page_size=page_size))


@router.get("/products/{slug}", response_model=ProductDetail, summary="Product details")
def product(slug: str, db: DbDep, response: Response, settings: SettingsDep) -> ProductDetail:
    _cacheable(response, settings)
    return service.get_product(db, slug)


@router.get(
    "/products/{slug}/brochure",
    response_model=BrochureOut,
    summary="The product's brochure: sections, numbered lines and the facts they state",
)
def brochure(slug: str, db: DbDep, response: Response, settings: SettingsDep) -> BrochureOut:
    _cacheable(response, settings)
    return service.get_brochure(db, slug)


# Used by policy-search-service to build its index. Under /internal/: never exposed by the gateway.
internal_router = APIRouter(prefix="/internal/catalogue", tags=["internal"])


@internal_router.get(
    "/brochures", response_model=list[BrochureOut], summary="All brochures with content hashes"
)
def all_brochures(db: DbDep) -> list[BrochureOut]:
    return service.list_brochures(db)


@router.get("/compare", response_model=CompareResponse, summary="Compare 2-4 products side by side")
def compare(
    db: DbDep,
    response: Response,
    settings: SettingsDep,
    slugs: Annotated[str, Query(description="Comma-separated product slugs", max_length=500)],
) -> CompareResponse:
    _cacheable(response, settings)
    return service.compare(db, slugs.split(","))


@router.post(
    "/products/{slug}/quote",
    response_model=QuoteResponse,
    summary="Price this product for a specific person or vehicle",
    responses={422: {"description": "Inputs outside the plan's limits (e.g. AGE_NOT_ELIGIBLE)"}},
)
def quote(
    slug: str,
    body: Annotated[QuoteRequest, Body()],
    db: DbDep,
    settings: SettingsDep,
) -> QuoteResponse:
    # Quotes are personal and time-limited: never cached (the gateway adds no-store).
    return service.quote(db, slug, body, settings)
