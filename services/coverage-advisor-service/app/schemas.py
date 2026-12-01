"""Pydantic models: the advisor's input questionnaire and its plan output."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_MONEY = 1_000 * 100_000 * 100 * 100  # Rs 1,000 crore in paise: rejects typos like 10^15

#: Reusable constrained type: an amount of money in paise, never negative, never absurd.
MoneyPaise = Annotated[int, Field(ge=0, le=MAX_MONEY)]


class CityTier(StrEnum):
    METRO = "metro"
    TIER2 = "tier2"
    TIER3 = "tier3"


class ProfileIn(BaseModel):
    """The questionnaire. Money is in paise, like everywhere in InsureWise."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "age": 29,
                "city_tier": "metro",
                "annual_income_paise": 1_800_000_00,
                "monthly_expenses_paise": 60_000_00,
                "has_spouse": True,
                "spouse_annual_income_paise": 0,
                "children_ages": [2],
                "dependent_parents": 0,
                "home_loan_paise": 40_00_000_00,
                "liquid_savings_paise": 3_00_000_00,
                "employer_health_cover_paise": 3_00_000_00,
                "owns_car": True,
                "car_age_years": 2,
            }
        },
    )

    age: int = Field(ge=18, le=60)
    city_tier: CityTier = CityTier.METRO
    annual_income_paise: int = Field(ge=0, le=MAX_MONEY)
    monthly_expenses_paise: int = Field(ge=0, le=MAX_MONEY)

    has_spouse: bool = False
    spouse_annual_income_paise: MoneyPaise = 0
    children_ages: list[int] = Field(default_factory=list, max_length=6)
    dependent_parents: int = Field(default=0, ge=0, le=2)

    home_loan_paise: MoneyPaise = 0
    other_loans_paise: MoneyPaise = 0
    future_goals_paise: int = Field(
        default=0,
        ge=0,
        le=MAX_MONEY,
        description="Lump sums your family would need: children's education, marriage...",
    )
    liquid_savings_paise: int = Field(
        default=0, ge=0, le=MAX_MONEY, description="Savings and investments the family could use."
    )
    existing_life_cover_paise: int = Field(
        default=0,
        ge=0,
        le=MAX_MONEY,
        description="Your OWN term/life policies (not employer cover).",
    )
    existing_health_cover_paise: int = Field(
        default=0, ge=0, le=MAX_MONEY, description="Your OWN health policy (not employer cover)."
    )
    employer_health_cover_paise: MoneyPaise = 0

    smoker: bool = False
    pre_existing_conditions: bool = False
    owns_car: bool = False
    car_age_years: int = Field(default=0, ge=0, le=40)
    owns_bike: bool = False
    bike_age_years: int = Field(default=0, ge=0, le=40)

    @model_validator(mode="after")
    def _consistent(self) -> "ProfileIn":
        # Cross-field rules: each field may be valid alone but contradict another.
        if self.spouse_annual_income_paise and not self.has_spouse:
            raise ValueError("spouse income given but has_spouse is false")
        if any(not 0 <= a <= 40 for a in self.children_ages):
            raise ValueError("children's ages must be between 0 and 40")
        return self

    @property
    def has_dependants(self) -> bool:
        return self.has_spouse or bool(self.children_ages) or self.dependent_parents > 0


class Line(BaseModel):
    label: str
    amount_paise: int
    display: str


class LifePlan(BaseModel):
    needed: bool
    recommended_cover_paise: int
    recommended_display: str
    term_years: int | None
    calculation: list[Line]
    rule_of_thumb: str | None
    insurer_limit_paise: int
    above_insurer_limit: bool
    reasons: list[str]


class HealthPlan(BaseModel):
    covers: str
    family_cover_paise: int
    family_cover_display: str
    existing_personal_cover_paise: int
    gap_paise: int
    gap_display: str
    structure: str
    parents_cover_paise: int | None
    parents_cover_display: str | None
    reasons: list[str]


class MotorPlan(BaseModel):
    vehicle: str
    recommended_plan: str
    addons: list[str]
    reasons: list[str]


class EmergencyFund(BaseModel):
    target_paise: int
    target_display: str
    current_paise: int
    on_track: bool
    note: str


class ProductSuggestion(BaseModel):
    slug: str
    name: str
    insurer_name: str
    claim_settlement_ratio: str
    annual_premium_paise: int
    annual_premium_display: str


class Suggestions(BaseModel):
    available: bool
    note: str | None = None
    life: list[ProductSuggestion] = []
    health: list[ProductSuggestion] = []


class CoveragePlan(BaseModel):
    id: str | None = None
    saved: bool = False
    headline: str
    priorities: list[str]
    life: LifePlan
    health: HealthPlan
    motor: list[MotorPlan]
    emergency_fund: EmergencyFund
    avoid: list[str]
    suggestions: Suggestions
    assumptions_version: str
    created_at: datetime
    disclaimer: str


class PlanListItem(BaseModel):
    id: str
    headline: str
    life_cover_paise: int
    health_cover_paise: int
    created_at: datetime
