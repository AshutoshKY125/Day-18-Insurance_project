"""Premium calculation: pure functions, no database, no HTTP. Easy to test exhaustively.

These are SIMPLIFIED, illustrative rating models: realistic in shape and order of
magnitude, but not any insurer's actual filed rates. Real insurers price with actuarial
tables approved by IRDAI.

All money is integer paise. ``Decimal`` is used for the multiplications and the result is
rounded half-up once per line, so the lines always add up to the total exactly.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from app.domain.enums import Category, MotorAddon, PlanType
from app.domain.features import HealthFeatures, MotorFeatures, ProductFeatures, TermFeatures
from insurewise_common.errors import ValidationFailedError
from insurewise_common.money import apply_rate_bps

PAISE_PER_LAKH = 100_000 * 100  # Rs 1 lakh = 1,00,000 rupees = 1,00,00,000 paise

# GST on premiums, in basis points. From 22 September 2025 the GST Council exempted
# INDIVIDUAL health and life insurance policies from GST; motor insurance stays at 18%.
# Tax rules change: keep them as data in one place, never scattered through the code.
GST_RATE_BPS: dict[Category, int] = {
    Category.HEALTH: 0,
    Category.TERM_LIFE: 0,
    Category.MOTOR_CAR: 1800,
    Category.MOTOR_BIKE: 1800,
}


class PricedProduct(Protocol):
    """What pricing needs from a product (the ORM ``Product`` satisfies it)."""

    category: str
    plan_type: str
    base_rate: int
    min_cover_paise: int
    max_cover_paise: int
    min_entry_age: int | None
    max_entry_age: int | None


@dataclass(frozen=True, slots=True)
class PriceLine:
    label: str
    amount_paise: int


@dataclass(frozen=True, slots=True)
class PriceBreakdown:
    base_lines: list[PriceLine]
    addon_lines: list[PriceLine] = field(default_factory=list)
    gst_rate_bps: int = 0

    @property
    def base_premium_paise(self) -> int:
        return sum(line.amount_paise for line in self.base_lines)

    @property
    def addons_paise(self) -> int:
        return sum(line.amount_paise for line in self.addon_lines)

    @property
    def gst_paise(self) -> int:
        return apply_rate_bps(self.base_premium_paise + self.addons_paise, self.gst_rate_bps)

    @property
    def total_paise(self) -> int:
        return self.base_premium_paise + self.addons_paise + self.gst_paise


def _paise(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _invalid(message: str, code: str, **details) -> ValidationFailedError:
    return ValidationFailedError(message, code=code, details=details)


def _check_cover(product: PricedProduct, cover_paise: int, *, step_paise: int) -> None:
    if not product.min_cover_paise <= cover_paise <= product.max_cover_paise:
        raise _invalid(
            "Cover amount is outside what this plan offers.",
            "COVER_OUT_OF_RANGE",
            min_paise=product.min_cover_paise,
            max_paise=product.max_cover_paise,
        )
    if cover_paise % step_paise:
        raise _invalid(
            "Cover must be a whole multiple of the plan's step.",
            "COVER_STEP",
            step_paise=step_paise,
        )


def _check_age(product: PricedProduct, age: int) -> None:
    low, high = product.min_entry_age, product.max_entry_age
    if low is not None and high is not None and not low <= age <= high:
        raise _invalid(
            f"This plan accepts people aged {low} to {high}.",
            "AGE_NOT_ELIGIBLE",
            min_age=low,
            max_age=high,
        )


# ------------------------------------------------------------------------------ health
#: Premium multiplier by the eldest member's age. Health risk rises steeply with age.
HEALTH_AGE_BANDS: tuple[tuple[int, Decimal], ...] = (
    (25, Decimal("0.85")),
    (35, Decimal("1.00")),
    (45, Decimal("1.35")),
    (55, Decimal("2.00")),
    (60, Decimal("2.80")),
    (65, Decimal("3.40")),
    (120, Decimal("4.20")),
)


def health_age_factor(age: int) -> Decimal:
    for upper_age, factor in HEALTH_AGE_BANDS:
        if age <= upper_age:
            return factor
    raise AssertionError("unreachable: last band covers every age")


def health_cover_units(sum_insured_paise: int) -> Decimal:
    """Pricing units for a sum insured. The first lakhs cost the most per lakh.

    Most claims are small, so the first 5 lakh of cover carries most of the risk, the
    next 5 lakh much less, and anything above 10 lakh is rarely used. That is why
    Rs 1 crore of cover costs far less than 20x Rs 5 lakh.
    """
    lakhs = Decimal(sum_insured_paise) / PAISE_PER_LAKH
    first = min(lakhs, Decimal(5))
    second = min(max(lakhs - 5, Decimal(0)), Decimal(5))
    rest = max(lakhs - 10, Decimal(0))
    return first + second * Decimal("0.45") + rest * Decimal("0.12")


def price_health(
    product: PricedProduct,
    features: HealthFeatures,
    *,
    eldest_member_age: int,
    adults: int,
    children: int,
    sum_insured_paise: int,
) -> PriceBreakdown:
    _check_age(product, eldest_member_age)
    _check_cover(product, sum_insured_paise, step_paise=PAISE_PER_LAKH)
    if adults > features.max_adults or children > features.max_children:
        raise _invalid(
            "This plan does not cover that many family members.",
            "TOO_MANY_MEMBERS",
            max_adults=features.max_adults,
            max_children=features.max_children,
        )

    members = 1 + Decimal("0.55") * (adults - 1) + Decimal("0.25") * children
    premium = (
        Decimal(product.base_rate)
        * health_cover_units(sum_insured_paise)
        * health_age_factor(eldest_member_age)
        * members
    )
    return PriceBreakdown(
        base_lines=[PriceLine("Base premium", _paise(premium))],
        gst_rate_bps=GST_RATE_BPS[Category.HEALTH],
    )


# ------------------------------------------------------------------------------- motor
#: Annual third-party premiums by engine size (paise), in the shape of the IRDAI tariff.
#: Third-party cover is a fixed, regulated price: every insurer charges the same.
CAR_TP_SLABS: tuple[tuple[int, int], ...] = ((1000, 209_400), (1500, 341_600), (10_000, 789_700))
BIKE_TP_SLABS: tuple[tuple[int, int], ...] = (
    (75, 53_800),
    (150, 71_400),
    (350, 136_600),
    (10_000, 280_400),
)

#: Owner-driver personal accident cover (Rs 15 lakh) is compulsory with third-party cover.
OWNER_PA_PREMIUM_PAISE = 37_500

#: Own-damage multiplier by vehicle age: older vehicles break down and get damaged more.
VEHICLE_AGE_FACTORS: tuple[tuple[int, Decimal], ...] = (
    (1, Decimal("1.00")),
    (3, Decimal("1.05")),
    (5, Decimal("1.10")),
    (10, Decimal("1.20")),
    (99, Decimal("1.30")),
)

ALLOWED_NCB_PERCENT = (0, 20, 25, 35, 45, 50)
ZERO_DEP_MAX_VEHICLE_AGE = 5

#: Add-on prices: percentages of the own-damage premium, or flat amounts.
ADDON_OD_BPS: dict[MotorAddon, int] = {
    MotorAddon.ZERO_DEPRECIATION: 2000,
    MotorAddon.ENGINE_PROTECTION: 800,
    MotorAddon.CONSUMABLES: 500,
}
ADDON_FLAT_PAISE: dict[tuple[Category, MotorAddon], int] = {
    (Category.MOTOR_CAR, MotorAddon.ROADSIDE_ASSISTANCE): 19_900,
    (Category.MOTOR_BIKE, MotorAddon.ROADSIDE_ASSISTANCE): 9_900,
}


def third_party_premium(category: Category, engine_cc: int) -> int:
    slabs = CAR_TP_SLABS if category is Category.MOTOR_CAR else BIKE_TP_SLABS
    for max_cc, premium in slabs:
        if engine_cc <= max_cc:
            return premium
    raise _invalid("Engine size not supported.", "ENGINE_CC_OUT_OF_RANGE")


def vehicle_age_factor(vehicle_age_years: int) -> Decimal:
    for upper, factor in VEHICLE_AGE_FACTORS:
        if vehicle_age_years <= upper:
            return factor
    raise AssertionError("unreachable")


def price_motor(
    product: PricedProduct,
    features: MotorFeatures,
    *,
    idv_paise: int | None,
    vehicle_age_years: int,
    engine_cc: int,
    ncb_percent: int,
    addons: list[MotorAddon],
) -> PriceBreakdown:
    category = Category(product.category)
    plan = PlanType(product.plan_type)
    if ncb_percent not in ALLOWED_NCB_PERCENT:
        raise _invalid("No-claim bonus must be one of the standard slabs.", "INVALID_NCB")

    lines: list[PriceLine] = []
    addon_lines: list[PriceLine] = []

    if plan in (PlanType.COMPREHENSIVE, PlanType.THIRD_PARTY):
        lines.append(
            PriceLine(
                "Third-party liability (fixed by IRDAI)", third_party_premium(category, engine_cc)
            )
        )
        lines.append(PriceLine("Owner-driver accident cover", OWNER_PA_PREMIUM_PAISE))

    if plan is PlanType.THIRD_PARTY:
        if addons:
            raise _invalid("Add-ons need own-damage cover.", "ADDONS_NOT_ALLOWED")
        return PriceBreakdown(lines, gst_rate_bps=GST_RATE_BPS[category])

    # Own damage: needed for COMPREHENSIVE and OWN_DAMAGE plans.
    if idv_paise is None:
        raise _invalid("Vehicle value (IDV) is required for own-damage cover.", "IDV_REQUIRED")
    _check_cover(product, idv_paise, step_paise=100)  # IDV in whole rupees
    gross_od = (
        Decimal(idv_paise)
        * product.base_rate
        / Decimal(10_000)
        * vehicle_age_factor(vehicle_age_years)
    )
    od = _paise(gross_od)
    ncb_discount = _paise(gross_od * ncb_percent / 100)
    lines.append(PriceLine("Own damage", od))
    if ncb_discount:
        lines.append(PriceLine(f"No-claim bonus ({ncb_percent}%)", -ncb_discount))
    net_od = od - ncb_discount

    for addon in dict.fromkeys(addons):  # de-duplicate, keep order
        if addon not in features.available_addons:
            raise _invalid(f"This plan does not offer the '{addon}' add-on.", "ADDON_NOT_AVAILABLE")
        if addon is MotorAddon.ZERO_DEPRECIATION and vehicle_age_years > ZERO_DEP_MAX_VEHICLE_AGE:
            raise _invalid(
                "Zero depreciation is only available for vehicles up to 5 years old.",
                "ADDON_NOT_ELIGIBLE",
            )
        if addon in ADDON_OD_BPS:
            amount = apply_rate_bps(net_od, ADDON_OD_BPS[addon])
        else:
            amount = ADDON_FLAT_PAISE[(category, addon)]
        addon_lines.append(PriceLine(f"Add-on: {addon.replace('_', ' ')}", amount))

    return PriceBreakdown(lines, addon_lines, gst_rate_bps=GST_RATE_BPS[category])


# ---------------------------------------------------------------------------- term life
TERM_REFERENCE_AGE = 30
TERM_AGE_GROWTH = Decimal("1.075")  # about +7.5% premium per year of age at entry
SMOKER_LOADING = Decimal("1.6")
MIN_TERM_YEARS, MAX_TERM_YEARS = 5, 50


def price_term(
    product: PricedProduct,
    features: TermFeatures,
    *,
    age: int,
    cover_paise: int,
    term_years: int,
    smoker: bool,
) -> PriceBreakdown:
    _check_age(product, age)
    _check_cover(product, cover_paise, step_paise=PAISE_PER_LAKH)
    if not MIN_TERM_YEARS <= term_years <= MAX_TERM_YEARS:
        raise _invalid("Policy term must be 5 to 50 years.", "TERM_OUT_OF_RANGE")
    if age + term_years > features.max_maturity_age:
        raise _invalid(
            f"Cover must end by age {features.max_maturity_age}.",
            "TERM_EXCEEDS_MATURITY_AGE",
            max_term_years=features.max_maturity_age - age,
        )

    lakhs = Decimal(cover_paise) / PAISE_PER_LAKH
    age_factor = TERM_AGE_GROWTH ** (age - TERM_REFERENCE_AGE)
    # Longer terms cost more per year: the insurer covers older (riskier) years too.
    term_factor = max(Decimal("0.70"), 1 + Decimal("0.012") * (term_years - 30))
    premium = Decimal(product.base_rate) * lakhs * age_factor * term_factor
    lines = [PriceLine("Base premium", _paise(premium))]
    if smoker:
        lines.append(PriceLine("Tobacco-user loading", _paise(premium * (SMOKER_LOADING - 1))))
    return PriceBreakdown(lines, gst_rate_bps=GST_RATE_BPS[Category.TERM_LIFE])


# ------------------------------------------------------------------- indicative premium
def indicative_premium(product: PricedProduct, features: ProductFeatures) -> int:
    """Annual premium (incl. GST) for a standard reference customer, for "from Rs X/year".

    Each category has one reference profile, clamped into the product's limits, so every
    product in a category is priced for the same person and lists sort fairly by price.
    """
    category = Category(product.category)

    def clamp(value: int) -> int:
        return max(product.min_cover_paise, min(product.max_cover_paise, value))

    if isinstance(features, HealthFeatures):
        age = max(30, product.min_entry_age or 30)
        family = PlanType(product.plan_type) is PlanType.FAMILY_FLOATER
        breakdown = price_health(
            product,
            features,
            eldest_member_age=age,
            adults=2 if family else 1,
            children=1 if family else 0,
            sum_insured_paise=clamp(5 * PAISE_PER_LAKH if not family else 10 * PAISE_PER_LAKH),
        )
    elif isinstance(features, MotorFeatures):
        car = category is Category.MOTOR_CAR
        breakdown = price_motor(
            product,
            features,
            idv_paise=None
            if PlanType(product.plan_type) is PlanType.THIRD_PARTY
            else clamp(6 * PAISE_PER_LAKH if car else 80_000 * 100),  # Rs 6 lakh / Rs 80,000
            vehicle_age_years=3 if car else 2,
            engine_cc=1197 if car else 125,
            ncb_percent=0,
            addons=[],
        )
    elif isinstance(features, TermFeatures):
        age = max(TERM_REFERENCE_AGE, product.min_entry_age or TERM_REFERENCE_AGE)
        breakdown = price_term(
            product,
            features,
            age=age,
            cover_paise=clamp(100 * PAISE_PER_LAKH),
            term_years=min(30, features.max_maturity_age - age),
            smoker=False,
        )
    else:  # pragma: no cover - all categories handled above
        raise TypeError(f"unknown features type {type(features).__name__}")
    return breakdown.total_paise
