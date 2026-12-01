from collections import Counter
from datetime import date

from sqlalchemy import func, select

from app import seed as seed_module
from app.domain.registration import STATE_NAMES, parse
from app.domain.status import evaluate
from app.models import Vehicle, VehiclePolicy
from app.services.lookup import mask_name, mask_policy_number

TODAY = date(2026, 12, 1)


class _Policy:
    def __init__(self, data: dict) -> None:
        self.__dict__.update(data)


def test_build_vehicles_is_deterministic():
    assert seed_module.build_vehicles(TODAY) == seed_module.build_vehicles(TODAY)


def test_every_generated_number_is_valid_and_unique():
    vehicles = seed_module.build_vehicles(TODAY)
    numbers = [v["registration_number"] for v in vehicles]
    assert len(numbers) == len(set(numbers)) == seed_module.TOTAL_VEHICLES
    for number in numbers:
        assert parse(number).number == number
    assert set(seed_module.COMMON_STATES) <= set(STATE_NAMES)


def test_status_mix_matches_the_documented_distribution():
    statuses = Counter(
        evaluate([_Policy(p) for p in v["policies"]], TODAY).status
        for v in seed_module.build_vehicles(TODAY)
    )
    share = {status: count / seed_module.TOTAL_VEHICLES for status, count in statuses.items()}
    assert 0.53 <= share["active"] <= 0.67
    assert 0.10 <= share["expiring_soon"] <= 0.20
    assert 0.10 <= share["expired"] <= 0.20
    assert 0.06 <= share["not_insured"] <= 0.14


def test_policies_never_start_before_registration():
    for vehicle in seed_module.build_vehicles(TODAY)[len(seed_module.DEMO_VEHICLES) :]:
        for policy in vehicle["policies"]:
            assert policy["start_date"] >= vehicle["registration_date"]


def test_demo_vehicles_have_their_documented_status():
    vehicles = {v["registration_number"]: v for v in seed_module.build_vehicles(TODAY)}
    for demo in seed_module.DEMO_VEHICLES:
        result = evaluate(
            [_Policy(p) for p in vehicles[demo.registration_number]["policies"]], TODAY
        )
        expected = "active" if demo.status == "renewed" else demo.status
        assert result.status == expected, demo.registration_number


def test_seed_is_idempotent_and_resettable(db):
    assert seed_module.seed(today=TODAY) == seed_module.TOTAL_VEHICLES
    assert seed_module.seed(today=TODAY) == 0
    assert seed_module.seed(reset=True, today=TODAY) == seed_module.TOTAL_VEHICLES
    assert db.scalar(select(func.count()).select_from(Vehicle)) == seed_module.TOTAL_VEHICLES
    assert db.scalar(select(func.count()).select_from(VehiclePolicy)) > 400


def test_masking():
    assert mask_name("Rahul Kumar Sharma") == "R*** K*** S***"
    assert mask_name("   ") == "***"
    assert mask_policy_number("SGI/MOT/2026/004512") == "SGI****4512"
    assert mask_policy_number("SHORT") == "****"
