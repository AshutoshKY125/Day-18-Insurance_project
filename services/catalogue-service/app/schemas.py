"""Pydantic models: the public API contract of catalogue-service."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import Category, MotorAddon


# ------------------------------------------------------------------------------ insurers
class InsurerBrief(BaseModel):
    slug: str
    name: str
    short_name: str
    claim_settlement_ratio_bps: int
    claim_settlement_ratio: str = Field(description="Display form, e.g. '97.12%'.")


class InsurerOut(InsurerBrief):
    kind: str
    founded_year: int
    network_hospitals: int | None
    network_garages: int | None
    product_count: int


# ------------------------------------------------------------------------------ products
class ProductSummary(BaseModel):
    """A product card in a list: enough to choose, not everything."""

    slug: str
    name: str
    category: Category
    category_label: str
    plan_type: str
    plan_type_label: str
    insurer: InsurerBrief
    indicative_premium_paise: int = Field(
        description="Yearly premium incl. GST for this category's reference customer."
    )
    indicative_premium_display: str
    rating: float = Field(description="Customer rating out of 5.")
    min_cover_paise: int
    max_cover_paise: int
    highlights: list[str]


class FeatureValue(BaseModel):
    key: str
    label: str
    help: str
    display: str


class QuoteHints(BaseModel):
    """Limits the frontend needs to build a valid quote form for this product."""

    min_cover_paise: int
    max_cover_paise: int
    min_entry_age: int | None
    max_entry_age: int | None
    max_adults: int | None = None
    max_children: int | None = None
    available_addons: list[MotorAddon] = []
    max_maturity_age: int | None = None


class ProductDetail(ProductSummary):
    description: str
    features: dict[str, Any]
    feature_list: list[FeatureValue]
    quote_hints: QuoteHints


class ProductSort(StrEnum):
    PREMIUM_ASC = "premium_asc"
    PREMIUM_DESC = "premium_desc"
    RATING = "rating"
    CLAIM_RATIO = "claim_ratio"
    NAME = "name"


# ------------------------------------------------------------------------------- compare
class CompareRow(BaseModel):
    key: str
    label: str
    help: str
    values: list[str] = Field(description="One display value per product, in product order.")
    best: list[int] = Field(description="Indexes of the product(s) with the best value.")


class CompareResponse(BaseModel):
    category: Category
    products: list[ProductSummary]
    rows: list[CompareRow]


# ---------------------------------------------------------------------------- categories
class LabelledValue(BaseModel):
    key: str
    label: str


class FeatureInfo(BaseModel):
    key: str
    label: str
    help: str


class CategoryInfo(BaseModel):
    key: Category
    label: str
    description: str
    plan_types: list[LabelledValue]
    features: list[FeatureInfo]
    product_count: int


# --------------------------------------------------------------------------------- quote
class HealthQuoteRequest(BaseModel):
    category: Literal["health"]
    eldest_member_age: int = Field(ge=18, le=99)
    adults: int = Field(default=1, ge=1, le=2)
    children: int = Field(default=0, ge=0, le=4)
    sum_insured_paise: int = Field(gt=0, description="Cover amount, a multiple of Rs 1 lakh.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "category": "health",
                "eldest_member_age": 30,
                "adults": 2,
                "children": 1,
                "sum_insured_paise": 1_000_000_000,
            }
        }
    )


class MotorQuoteRequest(BaseModel):
    category: Literal["motor_car", "motor_bike"]
    idv_paise: int | None = Field(
        default=None,
        gt=0,
        description="Insured Declared Value: today's market value of the vehicle. "
        "Not needed for third-party-only plans.",
    )
    vehicle_age_years: int = Field(ge=0, le=20)
    engine_cc: int = Field(ge=50, le=8000)
    ncb_percent: int = Field(default=0, description="No-claim bonus: 0, 20, 25, 35, 45 or 50.")
    addons: list[MotorAddon] = Field(default_factory=list, max_length=4)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "category": "motor_car",
                "idv_paise": 60_000_000,
                "vehicle_age_years": 3,
                "engine_cc": 1197,
                "ncb_percent": 20,
                "addons": ["zero_depreciation"],
            }
        }
    )


class TermQuoteRequest(BaseModel):
    category: Literal["term_life"]
    age: int = Field(ge=18, le=70)
    cover_paise: int = Field(gt=0, description="Payout to the family, a multiple of Rs 1 lakh.")
    term_years: int = Field(ge=5, le=50)
    smoker: bool = False

    @field_validator("cover_paise")
    @classmethod
    def _reasonable(cls, value: int) -> int:
        if value > 100 * 100 * 100_000 * 100:  # Rs 100 crore
            raise ValueError("cover above Rs 100 crore is not offered online")
        return value


#: Pydantic picks the right model by looking at ``category`` (a *discriminated union*).
QuoteRequest = Annotated[
    HealthQuoteRequest | MotorQuoteRequest | TermQuoteRequest, Field(discriminator="category")
]


class QuoteLine(BaseModel):
    label: str
    amount_paise: int
    amount_display: str


class QuoteResponse(BaseModel):
    product_slug: str
    product_name: str
    insurer_name: str
    category: Category
    plan_type: str
    lines: list[QuoteLine]
    base_premium_paise: int
    addons_paise: int
    gst_rate_bps: int
    gst_paise: int
    total_premium_paise: int
    total_premium_display: str
    quoted_at: datetime
    valid_until: datetime


# ------------------------------------------------------------------------------ brochure
class BrochureLineOut(BaseModel):
    n: int = Field(description="Line number within the brochure (1-based), for citations.")
    text: str
    keys: list[str] = Field(description="Fact keys this line states (links evidence to facts).")


class BrochureSectionOut(BaseModel):
    title: str
    lines: list[BrochureLineOut]


class BrochureOut(BaseModel):
    """A policy brochure generated from the product's structured data (ADR 0018)."""

    product_slug: str
    product_name: str
    insurer_name: str
    category: Category
    plan_type: str
    indicative_premium_paise: int
    claim_settlement_ratio_bps: int
    facts: dict[str, Any] = Field(description="Structured facts the brochure states.")
    sections: list[BrochureSectionOut]
    content_hash: str
