"""Catalogue use cases: browse, detail, compare, quote, insurers, categories."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.brochure import build_brochure
from app.domain.enums import (
    CATEGORY_LABELS,
    PLAN_TYPE_LABELS,
    PLAN_TYPES,
    Category,
    PlanType,
)
from app.domain.features import (
    FEATURE_ROWS,
    HealthFeatures,
    MotorFeatures,
    ProductFeatures,
    TermFeatures,
    highlights,
    parse_features,
)
from app.models import Insurer, Product
from app.repositories import catalogue as repo
from app.repositories.catalogue import ProductFilters
from app.schemas import (
    BrochureLineOut,
    BrochureOut,
    BrochureSectionOut,
    CategoryInfo,
    CompareResponse,
    CompareRow,
    FeatureInfo,
    FeatureValue,
    HealthQuoteRequest,
    InsurerBrief,
    InsurerOut,
    LabelledValue,
    MotorQuoteRequest,
    ProductDetail,
    ProductSort,
    ProductSummary,
    QuoteHints,
    QuoteLine,
    QuoteResponse,
    TermQuoteRequest,
)
from app.services import pricing
from insurewise_common.clock import utcnow
from insurewise_common.errors import NotFoundError, ValidationFailedError
from insurewise_common.money import format_inr
from insurewise_common.pagination import Page, PageParams

MIN_COMPARE, MAX_COMPARE = 2, 4


@dataclass(frozen=True, slots=True)
class ProductView:
    """A product with its insurer and its parsed, typed features."""

    product: Product
    insurer: Insurer
    features: ProductFeatures

    @classmethod
    def of(cls, product: Product) -> "ProductView":
        return cls(product, product.insurer, parse_features(product.category, product.features))


# -------------------------------------------------------------------------------- mapping
def _insurer_brief(insurer: Insurer) -> InsurerBrief:
    return InsurerBrief(
        slug=insurer.slug,
        name=insurer.name,
        short_name=insurer.short_name,
        claim_settlement_ratio_bps=insurer.claim_settlement_ratio_bps,
        claim_settlement_ratio=f"{insurer.claim_settlement_ratio_bps / 100:.2f}%",
    )


def _summary_fields(view: ProductView) -> dict:
    p = view.product
    category, plan = Category(p.category), PlanType(p.plan_type)
    return {
        "slug": p.slug,
        "name": p.name,
        "category": category,
        "category_label": CATEGORY_LABELS[category][0],
        "plan_type": plan,
        "plan_type_label": PLAN_TYPE_LABELS[plan],
        "insurer": _insurer_brief(view.insurer),
        "indicative_premium_paise": p.indicative_premium_paise,
        "indicative_premium_display": f"{format_inr(p.indicative_premium_paise)}/year",
        "rating": p.rating_x10 / 10,
        "min_cover_paise": p.min_cover_paise,
        "max_cover_paise": p.max_cover_paise,
        "highlights": highlights(category, plan, view.features),
    }


def to_summary(view: ProductView) -> ProductSummary:
    return ProductSummary(**_summary_fields(view))


def _quote_hints(view: ProductView) -> QuoteHints:
    p, f = view.product, view.features
    hints = QuoteHints(
        min_cover_paise=p.min_cover_paise,
        max_cover_paise=p.max_cover_paise,
        min_entry_age=p.min_entry_age,
        max_entry_age=p.max_entry_age,
    )
    if isinstance(f, HealthFeatures):
        return hints.model_copy(update={"max_adults": f.max_adults, "max_children": f.max_children})
    if isinstance(f, MotorFeatures):
        return hints.model_copy(update={"available_addons": list(f.available_addons)})
    return hints.model_copy(update={"max_maturity_age": f.max_maturity_age})


def to_detail(view: ProductView) -> ProductDetail:
    rows = FEATURE_ROWS[Category(view.product.category)]
    return ProductDetail(
        **_summary_fields(view),
        description=view.product.description,
        features=view.features.model_dump(mode="json"),
        feature_list=[
            FeatureValue(key=r.key, label=r.label, help=r.help, display=r.show(r.get(view)))
            for r in rows
        ],
        quote_hints=_quote_hints(view),
    )


# ------------------------------------------------------------------------------ use cases
def list_products(
    db: Session, filters: ProductFilters, sort: ProductSort, page: PageParams
) -> Page[ProductSummary]:
    rows, total = repo.list_products(db, filters, sort, page.offset, page.page_size)
    return Page[ProductSummary](
        items=[to_summary(ProductView.of(p)) for p in rows],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


def _get_view(db: Session, slug: str) -> ProductView:
    product = repo.get_product(db, slug)
    if product is None:
        raise NotFoundError("Product not found.", code="PRODUCT_NOT_FOUND", details={"slug": slug})
    return ProductView.of(product)


def get_product(db: Session, slug: str) -> ProductDetail:
    return to_detail(_get_view(db, slug))


def _best_indexes(raw: list, better: str | None) -> list[int]:
    """Indexes of the best value(s); none if there is no direction or all values tie."""
    if better is None or any(v is None for v in raw) or len(set(raw)) == 1:
        return []
    target = max(raw) if better == "higher" else min(raw)
    return [i for i, v in enumerate(raw) if v == target]


def compare(db: Session, slugs: list[str]) -> CompareResponse:
    unique = list(dict.fromkeys(s.strip() for s in slugs if s.strip()))
    if not MIN_COMPARE <= len(unique) <= MAX_COMPARE:
        raise ValidationFailedError(
            f"Choose {MIN_COMPARE} to {MAX_COMPARE} different products to compare.",
            code="COMPARE_COUNT",
        )
    found = {p.slug: p for p in repo.get_products(db, unique)}
    missing = [s for s in unique if s not in found]
    if missing:
        raise NotFoundError(
            "Some products were not found.", code="PRODUCT_NOT_FOUND", details={"slugs": missing}
        )
    views = [ProductView.of(found[s]) for s in unique]  # keep the order the user chose
    categories = {v.product.category for v in views}
    if len(categories) > 1:
        raise ValidationFailedError(
            "Only products of the same type can be compared (e.g. two health plans).",
            code="MIXED_CATEGORIES",
        )

    category = Category(categories.pop())
    premium_row = CompareRow(
        key="indicative_premium",
        label="Price for a typical customer",
        help="Yearly premium incl. GST for the same reference customer, so prices are comparable.",
        values=[f"{format_inr(v.product.indicative_premium_paise)}/year" for v in views],
        best=_best_indexes([v.product.indicative_premium_paise for v in views], "lower"),
    )
    feature_rows = []
    for row in FEATURE_ROWS[category]:
        raw = [row.get(v) for v in views]
        feature_rows.append(
            CompareRow(
                key=row.key,
                label=row.label,
                help=row.help,
                values=[row.show(value) for value in raw],
                best=_best_indexes(raw, row.better),
            )
        )
    return CompareResponse(
        category=category,
        products=[to_summary(v) for v in views],
        rows=[premium_row, *feature_rows],
    )


QuoteRequestModel = HealthQuoteRequest | MotorQuoteRequest | TermQuoteRequest


def quote(db: Session, slug: str, request: QuoteRequestModel, settings: Settings) -> QuoteResponse:
    view = _get_view(db, slug)
    product, features = view.product, view.features
    if request.category != product.category:
        raise ValidationFailedError(
            f"This is a {product.category} product; send a {product.category} quote request.",
            code="CATEGORY_MISMATCH",
        )

    if isinstance(request, HealthQuoteRequest) and isinstance(features, HealthFeatures):
        breakdown = pricing.price_health(
            product,
            features,
            eldest_member_age=request.eldest_member_age,
            adults=request.adults,
            children=request.children,
            sum_insured_paise=request.sum_insured_paise,
        )
    elif isinstance(request, MotorQuoteRequest) and isinstance(features, MotorFeatures):
        breakdown = pricing.price_motor(
            product,
            features,
            idv_paise=request.idv_paise,
            vehicle_age_years=request.vehicle_age_years,
            engine_cc=request.engine_cc,
            ncb_percent=request.ncb_percent,
            addons=request.addons,
        )
    elif isinstance(request, TermQuoteRequest) and isinstance(features, TermFeatures):
        breakdown = pricing.price_term(
            product,
            features,
            age=request.age,
            cover_paise=request.cover_paise,
            term_years=request.term_years,
            smoker=request.smoker,
        )
    else:  # pragma: no cover - category check above makes this impossible
        raise ValidationFailedError("Unsupported quote request.", code="CATEGORY_MISMATCH")

    lines = [
        QuoteLine(
            label=line.label,
            amount_paise=line.amount_paise,
            amount_display=format_inr(line.amount_paise),
        )
        for line in [*breakdown.base_lines, *breakdown.addon_lines]
    ]
    if breakdown.gst_rate_bps:
        lines.append(
            QuoteLine(
                label=f"GST ({breakdown.gst_rate_bps / 100:g}%)",
                amount_paise=breakdown.gst_paise,
                amount_display=format_inr(breakdown.gst_paise),
            )
        )
    now = utcnow()
    return QuoteResponse(
        product_slug=product.slug,
        product_name=product.name,
        insurer_name=view.insurer.name,
        category=Category(product.category),
        plan_type=product.plan_type,
        lines=lines,
        base_premium_paise=breakdown.base_premium_paise,
        addons_paise=breakdown.addons_paise,
        gst_rate_bps=breakdown.gst_rate_bps,
        gst_paise=breakdown.gst_paise,
        total_premium_paise=breakdown.total_paise,
        total_premium_display=format_inr(breakdown.total_paise),
        quoted_at=now,
        valid_until=now + timedelta(hours=settings.quote_validity_hours),
    )


def _insurer_out(insurer: Insurer, count: int) -> InsurerOut:
    return InsurerOut(
        **_insurer_brief(insurer).model_dump(),
        kind=insurer.kind,
        founded_year=insurer.founded_year,
        network_hospitals=insurer.network_hospitals,
        network_garages=insurer.network_garages,
        product_count=count,
    )


def list_insurers(db: Session) -> list[InsurerOut]:
    return [_insurer_out(i, c) for i, c in repo.list_insurers(db)]


def get_insurer(db: Session, slug: str) -> InsurerOut:
    found = repo.get_insurer(db, slug)
    if found is None:
        raise NotFoundError("Insurer not found.", code="INSURER_NOT_FOUND")
    return _insurer_out(*found)


def list_categories(db: Session) -> list[CategoryInfo]:
    counts = repo.product_counts_by_category(db)
    return [
        CategoryInfo(
            key=category,
            label=CATEGORY_LABELS[category][0],
            description=CATEGORY_LABELS[category][1],
            plan_types=[
                LabelledValue(key=plan, label=PLAN_TYPE_LABELS[plan])
                for plan in PLAN_TYPES[category]
            ],
            features=[
                FeatureInfo(key=r.key, label=r.label, help=r.help) for r in FEATURE_ROWS[category]
            ],
            product_count=counts.get(category, 0),
        )
        for category in Category
    ]


# ------------------------------------------------------------------------------ brochures
def _brochure_out(view: ProductView) -> BrochureOut:
    p = view.product
    brochure = build_brochure(
        slug=p.slug,
        name=p.name,
        insurer=view.insurer.name,
        category=p.category,
        plan_type=p.plan_type,
        features=view.features,
        min_cover_paise=p.min_cover_paise,
        max_cover_paise=p.max_cover_paise,
        min_entry_age=p.min_entry_age,
        max_entry_age=p.max_entry_age,
        description=p.description,
    )
    sections, n = [], 0
    for section in brochure.sections:
        lines = []
        for line in section.lines:
            n += 1
            lines.append(BrochureLineOut(n=n, text=line.text, keys=list(line.keys)))
        sections.append(BrochureSectionOut(title=section.title, lines=lines))
    return BrochureOut(
        product_slug=p.slug,
        product_name=p.name,
        insurer_name=view.insurer.name,
        category=Category(p.category),
        plan_type=p.plan_type,
        indicative_premium_paise=p.indicative_premium_paise,
        claim_settlement_ratio_bps=view.insurer.claim_settlement_ratio_bps,
        facts=brochure.facts,
        sections=sections,
        content_hash=brochure.content_hash(),
    )


def get_brochure(db: Session, slug: str) -> BrochureOut:
    return _brochure_out(_get_view(db, slug))


def list_brochures(db: Session) -> list[BrochureOut]:
    return [_brochure_out(ProductView.of(p)) for p in repo.all_products(db)]
