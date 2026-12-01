"""Planner maths and advice, with the example profile worked out by hand."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.domain.assumptions import DEFAULT, as_public_dict
from app.domain.planner import (
    annuity_factor,
    build_plan,
    insurer_limit,
    lakh_text,
    plan_emergency_fund,
    plan_health,
    plan_life,
    plan_motor,
    round_up,
    support_years,
)
from tests.conftest import LAKH, profile

SINGLE = {
    "has_spouse": False,
    "children_ages": [],
    "home_loan_paise": 0,
    "liquid_savings_paise": 0,
}


# ------------------------------------------------------------------------------ helpers
def test_annuity_factor():
    assert annuity_factor(Decimal("0.05"), 10).quantize(Decimal("0.0001")) == Decimal("7.7217")
    assert annuity_factor(Decimal(0), 7) == 7
    assert annuity_factor(Decimal("0.05"), 0) == 0


def test_real_return_is_after_inflation():
    assert DEFAULT.real_return.quantize(Decimal("0.0001")) == Decimal("0.0142")


@pytest.mark.parametrize(
    ("paise", "step", "expected"),
    [(1, 10, 10), (10, 10, 10), (11, 10, 20), (0, 10, 0)],
)
def test_round_up(paise, step, expected):
    assert round_up(paise, step) == expected


@pytest.mark.parametrize(
    ("paise", "text"),
    [
        (170 * LAKH, "₹1.7 crore"),
        (20 * LAKH, "₹20 lakh"),
        (7_50_000 * 100, "₹7.5 lakh"),
        (60_000 * 100, "₹60,000"),
    ],
)
def test_lakh_text(paise, text):
    assert lakh_text(paise) == text


# ------------------------------------------------------------------------------- life
def test_example_profile_worked_by_hand():
    """29, metro, Rs 60k/month expenses, non-earning spouse, child aged 2, Rs 40L loan, Rs 3L saved.

    yearly need   = 60,000 x 12 x 70%           = Rs 5,04,000
    support years = max(25 - 2, 60 - 29)         = 31
    living costs  = 5,04,000 x annuity(1.415%, 31) = 5,04,000 x 24.9543 = Rs 1,25,77,000 (rounded)
    need          = 1,25,77,000 + 40,00,000 - 3,00,000 = Rs 1,62,77,000
    cover         = rounded UP to the next Rs 10 lakh = Rs 1.7 crore
    """
    life = plan_life(profile())
    assert life.needed
    assert life.recommended_cover_paise == 170 * LAKH
    assert life.term_years == 31
    amounts = [line.amount_paise for line in life.calculation]
    assert amounts == [125_77_000 * 100, 40 * LAKH, -3 * LAKH, 170 * LAKH]
    assert "₹1.8 crore to ₹2.7 crore" in life.rule_of_thumb


def test_no_dependants_means_no_life_cover():
    life = plan_life(profile(**SINGLE))
    assert not life.needed
    assert life.recommended_cover_paise == 0
    assert "Nobody depends on your income" in life.reasons[0]


@pytest.mark.parametrize(
    ("overrides", "years"),
    [
        ({"children_ages": [2]}, 31),  # non-earning spouse until retirement dominates
        ({"children_ages": [5], "spouse_annual_income_paise": 1}, 20),  # child until 25
        ({"has_spouse": False, "children_ages": [], "dependent_parents": 1}, 15),
        ({"children_ages": [], "spouse_annual_income_paise": 1}, 0),
    ],
)
def test_support_years(overrides, years):
    assert support_years(profile(**overrides)) == years


def test_savings_and_cover_can_remove_the_need():
    life = plan_life(profile(existing_life_cover_paise=500 * LAKH))
    assert not life.needed
    assert "already meet" in life.reasons[0]


def test_small_need_rounds_up_to_minimum_cover():
    life = plan_life(
        profile(
            children_ages=[],
            spouse_annual_income_paise=1,
            home_loan_paise=5 * LAKH,
            liquid_savings_paise=0,
        )
    )
    assert life.recommended_cover_paise == DEFAULT.min_life_cover_paise


def test_spouse_income_reduces_need():
    without = plan_life(profile()).recommended_cover_paise
    with_income = plan_life(profile(spouse_annual_income_paise=3 * LAKH)).recommended_cover_paise
    assert with_income < without


def test_insurer_limit_flagged():
    life = plan_life(profile(annual_income_paise=3 * LAKH))
    assert life.insurer_limit_paise == 75 * LAKH  # 25x at age 29
    assert life.above_insurer_limit
    assert any("Insurers usually sell at most" in r for r in life.reasons)


@pytest.mark.parametrize(("age", "multiple"), [(29, 25), (40, 20), (48, 15), (55, 10)])
def test_insurer_multiples_by_age(age, multiple):
    assert insurer_limit(profile(age=age)) == profile().annual_income_paise * multiple


def test_term_capped_by_maturity_age():
    assert plan_life(profile(age=58)).term_years == 17  # 75 - 58


def test_smoker_note():
    assert any("tobacco" in r for r in plan_life(profile(smoker=True)).reasons)


# ----------------------------------------------------------------------------- health
@pytest.mark.parametrize(
    ("overrides", "cover_lakh"),
    [
        (SINGLE | {"city_tier": "metro"}, 10),
        (SINGLE | {"city_tier": "tier3"}, 5),
        ({"city_tier": "metro"}, 20),  # self + spouse + 1 child: base + 2 steps
        ({"city_tier": "tier2", "children_ages": [1, 4, 7]}, 17),  # capped at two steps
    ],
)
def test_health_cover_by_city_and_family(overrides, cover_lakh):
    assert plan_health(profile(**overrides)).family_cover_paise == cover_lakh * LAKH


def test_large_cover_suggests_base_plus_super_top_up():
    health = plan_health(profile())
    assert "super top-up" in health.structure
    assert health.gap_paise == 20 * LAKH


def test_existing_policy_is_kept_and_topped_up():
    health = plan_health(profile(existing_health_cover_paise=5 * LAKH))
    assert health.gap_paise == 15 * LAKH
    assert health.structure.startswith("Keep your ₹5 lakh policy")


def test_single_person_gets_individual_policy():
    assert (
        plan_health(profile(**SINGLE, city_tier="tier3")).structure
        == "One ₹5 lakh individual policy."
    )


def test_employer_cover_is_not_counted():
    health = plan_health(profile(employer_health_cover_paise=10 * LAKH))
    assert health.gap_paise == 20 * LAKH
    assert any("ends when you change jobs" in r for r in health.reasons)


def test_parents_get_a_separate_policy():
    health = plan_health(profile(dependent_parents=2))
    assert health.parents_cover_paise == 10 * LAKH
    assert any("SEPARATE" in r for r in health.reasons)


# ---------------------------------------------------------------------- motor & others
def test_motor_advice():
    young_car = plan_motor(profile(owns_car=True, car_age_years=2))[0]
    assert young_car.addons[0] == "Zero depreciation"
    old_car = plan_motor(profile(owns_car=True, car_age_years=12))[0]
    assert "Zero depreciation" not in old_car.addons
    old_bike = plan_motor(profile(owns_car=False, owns_bike=True, bike_age_years=6))[0]
    assert old_bike.recommended_plan == "third_party"
    assert plan_motor(profile(owns_car=False)) == []


def test_emergency_fund():
    short = plan_emergency_fund(profile(liquid_savings_paise=1 * LAKH))
    assert short.target_paise == 360_000 * 100 and not short.on_track
    assert plan_emergency_fund(profile(liquid_savings_paise=4 * LAKH)).on_track


def test_full_plan_order_and_honesty():
    plan = build_plan(profile())
    assert plan.headline == "Your first priority: add ₹20 lakh of health cover."
    assert plan.priorities[1].startswith("Buy ₹1.7 crore of term life cover")
    assert any("ULIP" in a for a in plan.avoid)

    single = build_plan(profile(**SINGLE))
    assert single.avoid[0].startswith("Buying life insurance just because")
    assert not any("term life" in p for p in single.priorities)


def test_well_covered_person():
    plan = build_plan(
        profile(
            **SINGLE
            | {
                "owns_car": False,
                "existing_health_cover_paise": 10 * LAKH,
                "liquid_savings_paise": 10 * LAKH,  # overrides SINGLE's 0 (dict merge)
            }
        )
    )
    assert plan.priorities == []
    assert plan.headline.startswith("You are well covered")


# -------------------------------------------------------------------------- validation
@pytest.mark.parametrize(
    "overrides",
    [
        {"age": 17},
        {"has_spouse": False, "spouse_annual_income_paise": 100},
        {"children_ages": [45]},
        {"annual_income_paise": -1},
        {"annual_income_paise": 10**15},
        {"favourite_colour": "blue"},  # extra="forbid"
    ],
)
def test_invalid_profiles_rejected(overrides):
    with pytest.raises(ValidationError):
        profile(**overrides)


def test_assumptions_are_published():
    data = as_public_dict()
    assert data["values"]["real_return_percent"] == "1.42"
    assert data["explanations"]["expense_continuation_percent"]
