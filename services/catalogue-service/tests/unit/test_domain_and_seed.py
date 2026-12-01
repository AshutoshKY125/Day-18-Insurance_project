import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app import seed as seed_module
from app.domain.enums import Category, PlanType
from app.domain.features import HealthFeatures, highlights, parse_features
from app.models import Product
from app.services.catalogue import _best_indexes


def test_features_reject_unknown_keys_and_bad_values():
    with pytest.raises(ValidationError):
        parse_features("term_life", {"max_maturity_age": 85, "colour": "blue"})
    with pytest.raises(ValidationError):
        parse_features("term_life", {"max_maturity_age": 150})


def test_highlights_speak_plainly():
    features = HealthFeatures(
        room_rent="one_percent_of_si",
        copay_percent=20,
        initial_waiting_days=30,
        ped_waiting_months=36,
        specific_illness_waiting_months=24,
        restoration=False,
        no_claim_bonus_percent=10,
        maternity_cover=False,
        pre_hospitalisation_days=30,
        post_hospitalisation_days=60,
        max_adults=1,
        max_children=0,
    )
    assert highlights(Category.HEALTH, PlanType.INDIVIDUAL, features) == [
        "Capped at 1% of cover per day",
        "20% co-pay",
        "Existing illnesses covered after 3 years",
    ]


@pytest.mark.parametrize(
    ("raw", "better", "expected"),
    [
        ([5, 9, 9], "higher", [1, 2]),
        ([5, 9, 3], "lower", [2]),
        ([4, 4], "higher", []),  # a tie highlights nothing
        ([1, None], "higher", []),  # missing data highlights nothing
        ([1, 2], None, []),  # no "better" direction
    ],
)
def test_best_indexes(raw, better, expected):
    assert _best_indexes(raw, better) == expected


def test_build_products_is_deterministic_and_complete():
    insurers = seed_module.load_insurers()
    first = seed_module.build_products(insurers)
    assert first == seed_module.build_products(insurers)
    assert len(first) == 60
    assert len({p["slug"] for p in first}) == 60
    counts = {c: sum(p["category"] == c for p in first) for c in Category}
    assert counts == {"health": 19, "motor_car": 15, "motor_bike": 10, "term_life": 16}
    for product in first:  # every generated product has valid features
        parse_features(product["category"], product["features"])


def test_products_only_from_licensed_insurer_kinds():
    kinds = {i["slug"]: i["kind"] for i in seed_module.load_insurers()}
    for product in seed_module.build_products(seed_module.load_insurers()):
        kind = kinds[product["insurer_slug"]]
        if product["category"] == "term_life":
            assert kind == "life"
        elif product["category"].startswith("motor"):
            assert kind == "general"
        else:
            assert kind in ("general", "health")


def test_seed_is_idempotent(db):
    assert seed_module.seed() == (12, 60)
    assert seed_module.seed() == (0, 0)
    assert seed_module.seed(reset=True) == (12, 60)
    assert db.scalar(select(func.count()).select_from(Product)) == 60
    assert db.scalar(select(func.min(Product.indicative_premium_paise))) > 0
