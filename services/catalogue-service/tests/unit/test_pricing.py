"""Pricing tests with hand-calculated expected values (worked out in the comments)."""

from dataclasses import dataclass
from decimal import Decimal

import pytest

from app.domain.enums import MotorAddon
from app.domain.features import HealthFeatures, MotorFeatures, TermFeatures
from app.services import pricing
from insurewise_common.errors import ValidationFailedError

LAKH = pricing.PAISE_PER_LAKH


@dataclass
class FakeProduct:
    category: str
    plan_type: str
    base_rate: int
    min_cover_paise: int
    max_cover_paise: int
    min_entry_age: int | None = None
    max_entry_age: int | None = None


HEALTH = FakeProduct("health", "individual", 150_000, 3 * LAKH, 100 * LAKH, 18, 65)
FLOATER = FakeProduct("health", "family_floater", 150_000, 5 * LAKH, 100 * LAKH, 18, 65)
HEALTH_F = HealthFeatures(
    room_rent="no_limit",
    copay_percent=0,
    initial_waiting_days=30,
    ped_waiting_months=24,
    specific_illness_waiting_months=24,
    restoration=True,
    no_claim_bonus_percent=50,
    maternity_cover=False,
    pre_hospitalisation_days=60,
    post_hospitalisation_days=180,
    max_adults=2,
    max_children=4,
)
CAR = FakeProduct("motor_car", "comprehensive", 200, 1 * LAKH, 50 * LAKH)
CAR_TP = FakeProduct("motor_car", "third_party", 0, 0, 0)
BIKE_TP = FakeProduct("motor_bike", "third_party", 0, 0, 0)
MOTOR_F = MotorFeatures(
    available_addons=("zero_depreciation", "roadside_assistance"),
    compulsory_deductible_paise=100_000,
    owner_pa_cover_paise=15 * LAKH,
    cashless_claims=True,
    claim_intimation_hours=24,
)
TERM = FakeProduct("term_life", "level_term", 12_000, 25 * LAKH, 1_000 * LAKH, 18, 65)
TERM_F = TermFeatures(max_maturity_age=85)


# --------------------------------------------------------------------------------- health
@pytest.mark.parametrize(
    ("lakhs", "units"),
    [(5, Decimal(5)), (10, Decimal("7.25")), (100, Decimal("18.05")), (3, Decimal(3))],
)
def test_health_cover_units_have_diminishing_cost(lakhs, units):
    # 10L = 5 + 5*0.45 ; 1 crore = 5 + 2.25 + 90*0.12
    assert pricing.health_cover_units(lakhs * LAKH) == units


def test_health_reference_price():
    # 1,50,000 paise/unit x 5 units x age 1.00 x 1 member = 7,50,000 paise = Rs 7,500
    b = pricing.price_health(
        HEALTH, HEALTH_F, eldest_member_age=30, adults=1, children=0, sum_insured_paise=5 * LAKH
    )
    assert b.base_premium_paise == 750_000
    assert b.gst_rate_bps == 0  # individual health insurance is GST-exempt since Sep 2025
    assert b.total_paise == 750_000


def test_health_family_and_age_factors():
    # members = 1 + 0.55 + 2*0.25 = 2.05 ; age 40 -> 1.35 ; 10L -> 7.25 units
    b = pricing.price_health(
        FLOATER, HEALTH_F, eldest_member_age=40, adults=2, children=2, sum_insured_paise=10 * LAKH
    )
    assert b.total_paise == round(150_000 * Decimal("7.25") * Decimal("1.35") * Decimal("2.05"))


@pytest.mark.parametrize(
    ("age", "factor"), [(18, "0.85"), (25, "0.85"), (26, "1.00"), (55, "2.00"), (75, "4.20")]
)
def test_health_age_bands(age, factor):
    assert pricing.health_age_factor(age) == Decimal(factor)


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"eldest_member_age": 70}, "AGE_NOT_ELIGIBLE"),
        ({"sum_insured_paise": 2 * LAKH}, "COVER_OUT_OF_RANGE"),
        ({"sum_insured_paise": 5 * LAKH + 100}, "COVER_STEP"),
        ({"children": 5}, "TOO_MANY_MEMBERS"),
    ],
)
def test_health_validation(kwargs, code):
    args = {"eldest_member_age": 30, "adults": 1, "children": 0, "sum_insured_paise": 5 * LAKH}
    with pytest.raises(ValidationFailedError) as info:
        pricing.price_health(HEALTH, HEALTH_F, **(args | kwargs))
    assert info.value.code == code


# ---------------------------------------------------------------------------------- motor
def test_motor_comprehensive_full_breakdown():
    b = pricing.price_motor(
        CAR,
        MOTOR_F,
        idv_paise=6 * LAKH,
        vehicle_age_years=3,
        engine_cc=1197,
        ncb_percent=20,
        addons=[MotorAddon.ZERO_DEPRECIATION],
    )
    amounts = {line.label: line.amount_paise for line in b.base_lines + b.addon_lines}
    # TP slab 1000-1500cc = 3,41,600 ; owner PA = 37,500
    assert amounts["Third-party liability (fixed by IRDAI)"] == 341_600
    assert amounts["Owner-driver accident cover"] == 37_500
    # OD = 6,00,00,000 x 2% x 1.05 = 12,60,000 ; NCB 20% = -2,52,000 ; net 10,08,000
    assert amounts["Own damage"] == 1_260_000
    assert amounts["No-claim bonus (20%)"] == -252_000
    # zero dep = 20% of net OD
    assert amounts["Add-on: zero depreciation"] == 201_600
    assert b.base_premium_paise == 1_387_100
    # GST 18% of (13,87,100 + 2,01,600) = 2,85,966
    assert b.gst_paise == 285_966
    assert b.total_paise == 1_874_666


@pytest.mark.parametrize(("cc", "premium"), [(800, 209_400), (1500, 341_600), (2000, 789_700)])
def test_car_third_party_slabs(cc, premium):
    b = pricing.price_motor(
        CAR_TP, MOTOR_F, idv_paise=None, vehicle_age_years=8, engine_cc=cc, ncb_percent=0, addons=[]
    )
    assert b.base_premium_paise == premium + pricing.OWNER_PA_PREMIUM_PAISE


@pytest.mark.parametrize(
    ("cc", "premium"), [(70, 53_800), (125, 71_400), (350, 136_600), (650, 280_400)]
)
def test_bike_third_party_slabs(cc, premium):
    assert pricing.third_party_premium(pricing.Category.MOTOR_BIKE, cc) == premium
    b = pricing.price_motor(
        BIKE_TP,
        MOTOR_F,
        idv_paise=None,
        vehicle_age_years=1,
        engine_cc=cc,
        ncb_percent=0,
        addons=[],
    )
    assert b.gst_rate_bps == 1800


@pytest.mark.parametrize(
    ("product", "kwargs", "code"),
    [
        (CAR, {"idv_paise": None}, "IDV_REQUIRED"),
        (CAR, {"ncb_percent": 30}, "INVALID_NCB"),
        (CAR, {"idv_paise": 60 * LAKH}, "COVER_OUT_OF_RANGE"),
        (CAR, {"addons": [MotorAddon.ENGINE_PROTECTION]}, "ADDON_NOT_AVAILABLE"),
        (
            CAR,
            {"vehicle_age_years": 7, "addons": [MotorAddon.ZERO_DEPRECIATION]},
            "ADDON_NOT_ELIGIBLE",
        ),
        (CAR_TP, {"addons": [MotorAddon.ROADSIDE_ASSISTANCE]}, "ADDONS_NOT_ALLOWED"),
        (CAR, {"engine_cc": 20_000}, "ENGINE_CC_OUT_OF_RANGE"),
    ],
)
def test_motor_validation(product, kwargs, code):
    args = {
        "idv_paise": 6 * LAKH,
        "vehicle_age_years": 3,
        "engine_cc": 1197,
        "ncb_percent": 0,
        "addons": [],
    }
    with pytest.raises(ValidationFailedError) as info:
        pricing.price_motor(product, MOTOR_F, **(args | kwargs))
    assert info.value.code == code


def test_flat_addon_and_duplicates():
    b = pricing.price_motor(
        CAR,
        MOTOR_F,
        idv_paise=6 * LAKH,
        vehicle_age_years=0,
        engine_cc=1197,
        ncb_percent=0,
        addons=[MotorAddon.ROADSIDE_ASSISTANCE, MotorAddon.ROADSIDE_ASSISTANCE],
    )
    assert [line.amount_paise for line in b.addon_lines] == [19_900]  # charged once


# ----------------------------------------------------------------------------------- term
def test_term_reference_price():
    # 12,000 paise/lakh x 100 lakh x 1.075^0 x term factor 1.0 = 12,00,000 = Rs 12,000
    b = pricing.price_term(
        TERM, TERM_F, age=30, cover_paise=100 * LAKH, term_years=30, smoker=False
    )
    assert b.total_paise == 1_200_000


def test_term_age_and_smoker():
    # age 35: 1.075^5 = 1.435629326... -> 17,22,755 ; smoker +60% of that
    b = pricing.price_term(TERM, TERM_F, age=35, cover_paise=100 * LAKH, term_years=30, smoker=True)
    assert b.base_lines[0].amount_paise == 1_722_755
    assert b.base_lines[1].amount_paise == round(Decimal("1722755.19140625") * Decimal("0.6"))


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"age": 66}, "AGE_NOT_ELIGIBLE"),
        ({"term_years": 4}, "TERM_OUT_OF_RANGE"),
        ({"age": 60, "term_years": 30}, "TERM_EXCEEDS_MATURITY_AGE"),
        ({"cover_paise": 10 * LAKH}, "COVER_OUT_OF_RANGE"),
    ],
)
def test_term_validation(kwargs, code):
    args = {"age": 30, "cover_paise": 100 * LAKH, "term_years": 30, "smoker": False}
    with pytest.raises(ValidationFailedError) as info:
        pricing.price_term(TERM, TERM_F, **(args | kwargs))
    assert info.value.code == code


def test_indicative_premium_uses_reference_profiles():
    assert pricing.indicative_premium(HEALTH, HEALTH_F) == 750_000
    assert pricing.indicative_premium(TERM, TERM_F) == 1_200_000
    tp = pricing.indicative_premium(CAR_TP, MOTOR_F)
    assert tp == round((341_600 + 37_500) * Decimal("1.18"))
