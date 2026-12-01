"""Product features: typed per category, stored as JSON, explained in plain language.

Different categories have completely different features (a car has no "waiting period",
a health plan has no "IDV"). Options for storing such data:

1. one wide table with every possible column, most of them NULL for each row;
2. a separate table per category (more joins, more migrations);
3. an "entity-attribute-value" table (``product_id, key, value``): flexible, untyped,
   painful to query;
4. **a JSON column validated by a Pydantic model per category** (chosen).

Option 4 keeps one ``products`` table, gives strict typing at the edges (bad data is
rejected on write and on read), and needs no migration to add a feature. The trade-off:
the database cannot index or filter inside the JSON portably, so anything we need to
filter or sort on (category, premium, insurer) stays a real column.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    ADDON_LABELS,
    PAYOUT_LABELS,
    RIDER_LABELS,
    ROOM_RENT_LABELS,
    Category,
    MotorAddon,
    PayoutOption,
    PlanType,
    RoomRent,
    TermRider,
)
from insurewise_common.money import format_inr


class _Features(BaseModel):
    # extra="forbid": a typo such as "copay_precent" is an error, not silently ignored data.
    model_config = ConfigDict(extra="forbid", frozen=True)


class HealthFeatures(_Features):
    room_rent: RoomRent
    copay_percent: int = Field(ge=0, le=50)
    initial_waiting_days: int = Field(ge=0, le=90)
    ped_waiting_months: int = Field(ge=0, le=48)
    specific_illness_waiting_months: int = Field(ge=0, le=48)
    restoration: bool
    no_claim_bonus_percent: int = Field(ge=0, le=100)
    maternity_cover: bool
    pre_hospitalisation_days: int = Field(ge=0, le=90)
    post_hospitalisation_days: int = Field(ge=0, le=180)
    max_adults: int = Field(ge=1, le=2)
    max_children: int = Field(ge=0, le=4)


class MotorFeatures(_Features):
    available_addons: tuple[MotorAddon, ...] = ()
    compulsory_deductible_paise: int = Field(ge=0)
    owner_pa_cover_paise: int = Field(ge=0)
    cashless_claims: bool
    claim_intimation_hours: int = Field(ge=1, le=168)


class TermFeatures(_Features):
    max_maturity_age: int = Field(ge=60, le=100)
    riders: tuple[TermRider, ...] = ()
    payout_options: tuple[PayoutOption, ...] = (PayoutOption.LUMP_SUM,)
    return_of_premium: bool = False


ProductFeatures = HealthFeatures | MotorFeatures | TermFeatures

FEATURE_MODELS: dict[Category, type[_Features]] = {
    Category.HEALTH: HealthFeatures,
    Category.MOTOR_CAR: MotorFeatures,
    Category.MOTOR_BIKE: MotorFeatures,
    Category.TERM_LIFE: TermFeatures,
}


def parse_features(category: Category | str, raw: dict[str, Any]) -> ProductFeatures:
    """Validate stored JSON into the category's feature model (raises on bad data)."""
    return FEATURE_MODELS[Category(category)].model_validate(raw)  # type: ignore[return-value]


# ----------------------------------------------------------------- plain-language rows
def _yes_no(value: bool) -> str:
    return "Yes" if value else "No"


def _months(value: int) -> str:
    if value == 0:
        return "None"
    if value % 12 == 0:
        years = value // 12
        return f"{years} year{'s' if years > 1 else ''}"
    return f"{value} months"


def _days(value: int) -> str:
    return "None" if value == 0 else f"{value} days"


def _percent(value: int) -> str:
    return f"{value}%"


def _count(value: int | None) -> str:
    return "-" if value is None else f"{value:,}"


def _ratio(bps: int) -> str:
    return f"{bps / 100:.2f}%"


def _labels(mapping: dict) -> Callable[[Any], str]:
    def render(values: Any) -> str:
        if isinstance(values, tuple | list):
            return ", ".join(mapping[v] for v in values) if values else "None"
        return mapping[values]

    return render


Better = Literal["higher", "lower"] | None


@dataclass(frozen=True, slots=True)
class FeatureRow:
    """One line of the comparison table.

    ``get`` extracts a raw value from a ProductView, ``show`` renders it for people, and
    ``better`` tells the UI which direction is good, so it can highlight the best plan.
    """

    key: str
    label: str
    help: str
    get: Callable[[Any], Any]
    show: Callable[[Any], str]
    better: Better = None


def _f(name: str) -> Callable[[Any], Any]:
    return lambda view: getattr(view.features, name)


_CLAIM_RATIO = FeatureRow(
    "claim_settlement_ratio",
    "Claim settlement ratio",
    "Out of every 100 claims the insurer received last year, how many it paid.",
    lambda v: v.insurer.claim_settlement_ratio_bps,
    _ratio,
    "higher",
)

FEATURE_ROWS: dict[Category, tuple[FeatureRow, ...]] = {
    Category.HEALTH: (
        _CLAIM_RATIO,
        FeatureRow(
            "network_hospitals",
            "Cashless hospitals",
            "Hospitals where the insurer pays the bill directly, so you pay nothing upfront.",
            lambda v: v.insurer.network_hospitals,
            _count,
            "higher",
        ),
        FeatureRow(
            "room_rent",
            "Hospital room",
            "Room-rent caps are a hidden trap: a costlier room shrinks the whole bill payout "
            "in proportion, not just the room charge.",
            _f("room_rent"),
            _labels(ROOM_RENT_LABELS),
        ),
        FeatureRow(
            "copay_percent",
            "Co-payment",
            "The share of every claim you pay yourself. 20% co-pay on a ₹5 lakh bill = ₹1 lakh "
            "from your pocket.",
            _f("copay_percent"),
            _percent,
            "lower",
        ),
        FeatureRow(
            "initial_waiting_days",
            "Initial waiting period",
            "Days after buying during which only accidents are covered.",
            _f("initial_waiting_days"),
            _days,
            "lower",
        ),
        FeatureRow(
            "ped_waiting_months",
            "Waiting period for existing illnesses",
            "How long before conditions you already have (diabetes, BP...) are covered.",
            _f("ped_waiting_months"),
            _months,
            "lower",
        ),
        FeatureRow(
            "specific_illness_waiting_months",
            "Waiting period for listed illnesses",
            "Some treatments (cataract, hernia, joint replacement...) wait longer.",
            _f("specific_illness_waiting_months"),
            _months,
            "lower",
        ),
        FeatureRow(
            "restoration",
            "Cover refill (restoration)",
            "If you use up your cover in a year, it is refilled for another illness.",
            _f("restoration"),
            _yes_no,
            "higher",
        ),
        FeatureRow(
            "no_claim_bonus_percent",
            "No-claim bonus",
            "Extra cover added each claim-free year, up to this % of your base cover.",
            _f("no_claim_bonus_percent"),
            _percent,
            "higher",
        ),
        FeatureRow(
            "maternity_cover",
            "Maternity",
            "Delivery expenses covered (usually after a 2-4 year wait).",
            _f("maternity_cover"),
            _yes_no,
            "higher",
        ),
        FeatureRow(
            "post_hospitalisation_days",
            "After-discharge expenses",
            "Medicines and tests after discharge are covered for this many days.",
            _f("post_hospitalisation_days"),
            _days,
            "higher",
        ),
    ),
    Category.TERM_LIFE: (
        _CLAIM_RATIO,
        FeatureRow(
            "max_maturity_age",
            "Cover up to age",
            "The latest age until which your family stays protected.",
            _f("max_maturity_age"),
            lambda age: f"{age} years",
            "higher",
        ),
        FeatureRow(
            "return_of_premium",
            "Premiums returned if you survive",
            "Sounds attractive but costs 2-3x more; a level term plan + investing the "
            "difference usually leaves you better off.",
            _f("return_of_premium"),
            _yes_no,
        ),
        FeatureRow(
            "riders",
            "Optional add-on riders",
            "Extra covers you can attach for a small additional premium.",
            _f("riders"),
            _labels(RIDER_LABELS),
        ),
        FeatureRow(
            "payout_options",
            "How the family is paid",
            "Monthly income options protect a lump sum from being spent too quickly.",
            _f("payout_options"),
            _labels(PAYOUT_LABELS),
        ),
    ),
}

_MOTOR_ROWS: tuple[FeatureRow, ...] = (
    _CLAIM_RATIO,
    FeatureRow(
        "network_garages",
        "Cashless garages",
        "Garages where repairs are paid directly by the insurer.",
        lambda v: v.insurer.network_garages,
        _count,
        "higher",
    ),
    FeatureRow(
        "available_addons",
        "Available add-ons",
        "Optional extras. Zero depreciation is the most valuable for cars under 5 years old.",
        _f("available_addons"),
        _labels(ADDON_LABELS),
    ),
    FeatureRow(
        "compulsory_deductible_paise",
        "Compulsory deductible",
        "The fixed amount you pay yourself on every own-damage claim.",
        _f("compulsory_deductible_paise"),
        format_inr,
        "lower",
    ),
    FeatureRow(
        "owner_pa_cover_paise",
        "Owner-driver accident cover",
        "Payout if the owner-driver dies or is permanently disabled in an accident.",
        _f("owner_pa_cover_paise"),
        format_inr,
        "higher",
    ),
    FeatureRow(
        "claim_intimation_hours",
        "Report a claim within",
        "Late reporting is a common reason for rejected claims.",
        _f("claim_intimation_hours"),
        lambda h: f"{h} hours",
        "higher",
    ),
)
FEATURE_ROWS[Category.MOTOR_CAR] = _MOTOR_ROWS
FEATURE_ROWS[Category.MOTOR_BIKE] = _MOTOR_ROWS


# --------------------------------------------------------------------------- highlights
def highlights(category: Category, plan_type: PlanType, features: ProductFeatures) -> list[str]:
    """Three or four short facts for a product card: the things people actually miss."""
    if isinstance(features, HealthFeatures):
        items = [ROOM_RENT_LABELS[features.room_rent]]
        items.append(
            "No co-payment" if features.copay_percent == 0 else f"{features.copay_percent}% co-pay"
        )
        items.append(f"Existing illnesses covered after {_months(features.ped_waiting_months)}")
        if features.restoration:
            items.append("Cover refills if used up")
        return items
    if isinstance(features, MotorFeatures):
        if plan_type is PlanType.THIRD_PARTY:
            return ["Legal minimum cover", "Does NOT repair your own vehicle"]
        items = []
        if MotorAddon.ZERO_DEPRECIATION in features.available_addons:
            items.append("Zero-depreciation add-on available")
        items.append(f"Deductible {format_inr(features.compulsory_deductible_paise)} per claim")
        if features.cashless_claims:
            items.append("Cashless repairs")
        return items
    if not isinstance(features, TermFeatures):  # pragma: no cover - all categories handled
        raise TypeError(f"unknown features type {type(features).__name__}")
    items = [f"Covers you up to age {features.max_maturity_age}"]
    if features.return_of_premium:
        items.append("Premiums returned if you survive the term")
    if features.riders:
        items.append(f"{len(features.riders)} optional riders")
    return items
