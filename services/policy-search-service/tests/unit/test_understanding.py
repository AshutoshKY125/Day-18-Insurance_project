import json

import pytest

from app.services.llm import LlmGateway
from app.services.understanding import parse_budget_paise, understand, understand_with_rules
from tests.conftest import ScriptedChat


@pytest.mark.parametrize(
    ("text", "paise"),
    [
        ("under 20k", 2_000_000),
        ("below Rs 1.5 lakh", 15_000_000),
        ("budget of ₹25,000", 2_500_000),
        ("₹12,000 per year", 1_200_000),
        ("upto 9000", 900_000),
        ("cover of 10 lakh", None),  # a sum insured, not a premium budget
        ("under 5", None),
    ],
)
def test_budget(text, paise):
    assert parse_budget_paise(text.lower()) == paise


def test_flagship_query():
    intent = understand_with_rules(
        "Health insurance for senior citizens under ₹20,000 with no co-pay and short waiting"
    )
    assert intent.category == "health"
    assert intent.plan_type == "senior_citizen"
    assert intent.max_premium_paise == 2_000_000
    assert intent.requirements == ["no_copay", "short_waiting"]


def test_motor_and_term_queries():
    car = understand_with_rules("car insurance with zero dep and engine protection")
    assert (car.category, car.requirements) == ("motor_car", ["zero_dep", "engine_protection"])
    bike = understand_with_rules("two wheeler third party")
    assert (bike.category, bike.plan_type) == ("motor_bike", "third_party")
    term = understand_with_rules("term plan with critical illness and monthly income")
    assert term.category == "term_life"
    assert term.requirements == ["critical_illness", "monthly_income"]


def test_requirement_alone_implies_category():
    assert understand_with_rules("something with maternity and opd").category == "health"


def test_llm_adds_only_allowed_keys_and_never_budget():
    reply = json.dumps(
        {
            "category": "health",
            "plan_type": "family_floater",
            "requirements": ["maternity", "made_up", "zero_dep"],
            "max_premium": 1,
        }
    )
    intent = understand(
        "cover for us and our baby, under 30k", LlmGateway(ScriptedChat(lambda s, u: reply))
    )
    assert (intent.category, intent.plan_type) == ("health", "family_floater")
    assert intent.max_premium_paise == 3_000_000  # from the rules, not the model
    assert intent.requirements == ["maternity"]  # unknown and off-category keys dropped
    assert intent.source == "rules+llm"


def test_llm_failure_falls_back_to_rules():
    def boom(system, user):
        raise TimeoutError

    intent = understand("health plan with opd", LlmGateway(ScriptedChat(boom)))
    assert intent.source == "rules"
    assert intent.requirements == ["opd"]
