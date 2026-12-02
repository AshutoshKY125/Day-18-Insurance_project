"""Queries for insurers and products."""

from dataclasses import dataclass

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app.models import Insurer, Product
from app.schemas import ProductSort

#: Sort orders. Each ends with Product.id as a TIE-BREAKER: without a unique last key, rows
#: with equal premiums may come back in a different order on each query, and pagination
#: would then show some products twice and skip others.
_ORDERINGS = {
    ProductSort.PREMIUM_ASC: (Product.indicative_premium_paise.asc(), Product.id.asc()),
    ProductSort.PREMIUM_DESC: (Product.indicative_premium_paise.desc(), Product.id.asc()),
    ProductSort.RATING: (Product.rating_x10.desc(), Product.id.asc()),
    ProductSort.CLAIM_RATIO: (Insurer.claim_settlement_ratio_bps.desc(), Product.id.asc()),
    ProductSort.NAME: (Product.name.asc(), Product.id.asc()),
}


@dataclass(frozen=True, slots=True)
class ProductFilters:
    category: str | None = None
    insurer_slug: str | None = None
    plan_type: str | None = None
    search: str | None = None
    max_premium_paise: int | None = None
    min_rating_x10: int | None = None


def _escape_like(text: str) -> str:
    """Treat %, _ and \\ in user input as literal characters, not LIKE wildcards.

    Without this, searching for "100%" would match everything starting with "100", and a
    search for "_" would match every single-character position. That is not SQL injection
    (values are still bound parameters), but it is wrong and can make queries slow.
    """
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _product_query(filters: ProductFilters) -> Select:
    stmt = (
        select(Product)
        .join(Product.insurer)
        # contains_eager: fill product.insurer from THIS join instead of one extra query
        # per product later (the "N+1 queries" problem).
        .options(contains_eager(Product.insurer))
        .where(Product.is_active.is_(True))
    )
    if filters.category:
        stmt = stmt.where(Product.category == filters.category)
    if filters.insurer_slug:
        stmt = stmt.where(Insurer.slug == filters.insurer_slug)
    if filters.plan_type:
        stmt = stmt.where(Product.plan_type == filters.plan_type)
    if filters.search:
        pattern = f"%{_escape_like(filters.search.strip())}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Insurer.name.ilike(pattern, escape="\\"),
            )
        )
    if filters.max_premium_paise is not None:
        stmt = stmt.where(Product.indicative_premium_paise <= filters.max_premium_paise)
    if filters.min_rating_x10 is not None:
        stmt = stmt.where(Product.rating_x10 >= filters.min_rating_x10)
    return stmt


def list_products(
    db: Session, filters: ProductFilters, sort: ProductSort, offset: int, limit: int
) -> tuple[list[Product], int]:
    """One page of products plus the total number of matches (for the pager)."""
    stmt = _product_query(filters)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.order_by(*_ORDERINGS[sort]).offset(offset).limit(limit)).all()
    return list(rows), total


def get_product(db: Session, slug: str) -> Product | None:
    stmt = _product_query(ProductFilters()).where(Product.slug == slug)
    return db.scalar(stmt)


def get_products(db: Session, slugs: list[str]) -> list[Product]:
    stmt = _product_query(ProductFilters()).where(Product.slug.in_(slugs))
    return list(db.scalars(stmt))


def list_insurers(db: Session) -> list[tuple[Insurer, int]]:
    """Every insurer with its number of active products, in one query (GROUP BY)."""
    stmt = (
        select(Insurer, func.count(Product.id))
        .outerjoin(Product, (Product.insurer_id == Insurer.id) & Product.is_active.is_(True))
        .group_by(Insurer.id)
        .order_by(Insurer.name)
    )
    return [(insurer, count) for insurer, count in db.execute(stmt)]


def get_insurer(db: Session, slug: str) -> tuple[Insurer, int] | None:
    for insurer, count in list_insurers(db):
        if insurer.slug == slug:
            return insurer, count
    return None


def product_counts_by_category(db: Session) -> dict[str, int]:
    stmt = (
        select(Product.category, func.count(Product.id))
        .where(Product.is_active.is_(True))
        .group_by(Product.category)
    )
    return {category: count for category, count in db.execute(stmt)}


def all_products(db: Session) -> list[Product]:
    """Every product with its insurer (for brochure indexing)."""
    return list(db.scalars(_product_query(ProductFilters()).order_by(Product.id)))
