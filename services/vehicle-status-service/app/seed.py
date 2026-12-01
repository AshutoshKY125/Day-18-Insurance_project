"""Fill vehicle-status-service with 500 synthetic vehicles and their policy history.

Usage (from services/vehicle-status-service):
    .\\.venv\\Scripts\\python.exe -m app.seed            # add what is missing
    .\\.venv\\Scripts\\python.exe -m app.seed --reset    # wipe this service's tables first

Dates are generated RELATIVE TO TODAY (Indian date) so the mix of statuses is right on
the day you seed. Statuses drift as days pass (an "expiring soon" vehicle eventually
expires), so re-run with --reset to refresh the demo.

Distribution: ~60% active, ~15% expiring within 30 days, ~15% expired, ~10% never insured.
The DEMO_VEHICLES below always have the same, documented status.
"""

import argparse
import json
import random
from dataclasses import dataclass
from datetime import date, timedelta

from faker import Faker
from sqlalchemy import delete, select

from app.config import FIXTURES_DIR
from app.database import SessionLocal
from app.models import Vehicle, VehiclePolicy
from insurewise_common.clock import today_ist

SEED = 42
TOTAL_VEHICLES = 500
POLICY_DAYS = 365

CARS = {
    "Maruti Suzuki": ["Swift", "Baleno", "Dzire", "Brezza", "Ertiga", "Wagon R"],
    "Hyundai": ["i20", "Creta", "Venue", "Verna"],
    "Tata": ["Nexon", "Punch", "Tiago", "Harrier"],
    "Mahindra": ["XUV700", "Scorpio-N", "Thar", "XUV 3XO"],
    "Kia": ["Seltos", "Sonet"],
    "Toyota": ["Innova Crysta", "Glanza", "Hyryder"],
    "Honda": ["City", "Amaze"],
}
BIKES = {
    "Hero": ["Splendor Plus", "HF Deluxe", "Xtreme 125R"],
    "Honda": ["Activa 6G", "Shine", "SP 125"],
    "Bajaj": ["Pulsar 150", "Platina 110"],
    "TVS": ["Jupiter", "Apache RTR 160", "Raider 125"],
    "Royal Enfield": ["Classic 350", "Hunter 350"],
    "Ather": ["450X"],
    "Ola Electric": ["S1 Pro"],
}
ELECTRIC_BIKE_MAKES = {"Ather", "Ola Electric"}
COMMON_STATES = ["MH", "KA", "DL", "TN", "UP", "GJ", "RJ", "WB", "TS", "KL", "HR", "PB", "MP"]
SERIES_LETTERS = "ABCDEFGHJKLMNPRSTUVWXYZ"  # I and O are not used: they look like 1 and 0


@dataclass(frozen=True)
class DemoVehicle:
    """A hand-picked vehicle with a guaranteed status, for docs, demos and smoke tests."""

    registration_number: str
    vehicle_class: str
    make: str
    model: str
    status: str  # what the scenario produces on the seeding day
    policy_type: str = "comprehensive"
    days_offset: int = 0  # meaning depends on status (see _demo_policies)


DEMO_VEHICLES = (
    DemoVehicle("MH12AB1234", "car", "Maruti Suzuki", "Swift", "active", days_offset=200),
    DemoVehicle("KA05MJ2024", "car", "Hyundai", "Creta", "expiring_soon", days_offset=12),
    DemoVehicle("DL3CAB0001", "car", "Tata", "Nexon", "expired", days_offset=45),
    DemoVehicle("GJ01RT7777", "car", "Honda", "City", "expired", days_offset=400),
    DemoVehicle("TN09XY9999", "bike", "TVS", "Jupiter", "not_insured"),
    DemoVehicle("UP32GH4321", "bike", "Hero", "Splendor Plus", "active", "third_party", 90),
    DemoVehicle("22BH1234AA", "car", "Kia", "Seltos", "renewed", days_offset=10),
)


def load_motor_insurers() -> list[dict]:
    data = json.loads((FIXTURES_DIR / "insurers.json").read_text(encoding="utf-8"))
    return [i for i in data["insurers"] if i["kind"] == "general"]


def _registration(rng: random.Random, taken: set[str]) -> str:
    while True:
        state = rng.choice(COMMON_STATES)
        rto = rng.randint(1, 13) if state == "DL" else rng.randint(1, 50)
        rto_part = str(rto) if state == "DL" else f"{rto:02d}"
        series = "".join(rng.choice(SERIES_LETTERS) for _ in range(rng.choice([1, 2, 2, 2])))
        number = f"{state}{rto_part}{series}{rng.randint(1, 9999):04d}"
        if number not in taken:
            taken.add(number)
            return number


def _policy(insurer: dict, policy_type: str, start: date, counter: list[int]) -> dict:
    counter[0] += 1
    return {
        "insurer_name": insurer["name"],
        "policy_number": f"{insurer['policy_prefix']}/MOT/{start.year}/{counter[0]:06d}",
        "policy_type": policy_type,
        "start_date": start,
        "end_date": start + timedelta(days=POLICY_DAYS - 1),
    }


def _history(rng, insurers, policy_type, last_end: date, registered: date, counter) -> list[dict]:
    """Consecutive yearly policies ending on ``last_end``, never before registration."""
    policies = []
    start = last_end - timedelta(days=POLICY_DAYS - 1)
    for _ in range(rng.randint(1, 3)):
        if start < registered:
            break
        policies.append(_policy(rng.choice(insurers), policy_type, start, counter))
        start -= timedelta(days=POLICY_DAYS)
    return policies


def _demo_policies(demo: DemoVehicle, insurers, today: date, counter) -> list[dict]:
    insurer = insurers[0]
    if demo.status == "not_insured":
        return []
    if demo.status == "expired":
        end = today - timedelta(days=demo.days_offset)
    else:  # active, expiring_soon, renewed: current policy ends days_offset days from today
        end = today + timedelta(days=demo.days_offset)
    current = _policy(insurer, demo.policy_type, end - timedelta(days=POLICY_DAYS - 1), counter)
    policies = [current]
    if demo.status == "renewed":  # renewal already bought, starts the day after expiry
        policies.append(_policy(insurers[1], demo.policy_type, end + timedelta(days=1), counter))
    return policies


def build_vehicles(today: date) -> list[dict]:
    """Deterministic vehicles + policies relative to ``today`` (pure: no database)."""
    rng = random.Random(SEED)
    fake = Faker("en_IN")
    fake.seed_instance(SEED)
    insurers = load_motor_insurers()
    counter = [0]
    taken = {d.registration_number for d in DEMO_VEHICLES}
    vehicles = []

    for demo in DEMO_VEHICLES:
        vehicles.append(
            {
                "registration_number": demo.registration_number,
                "vehicle_class": demo.vehicle_class,
                "make": demo.make,
                "model": demo.model,
                "fuel_type": "petrol",
                "registration_date": today - timedelta(days=3 * 365),
                "owner_name": fake.name(),
                "policies": _demo_policies(demo, insurers, today, counter),
            }
        )

    while len(vehicles) < TOTAL_VEHICLES:
        is_car = rng.random() < 0.55
        catalogue = CARS if is_car else BIKES
        make = rng.choice(list(catalogue))
        if is_car:
            fuel = rng.choices(["petrol", "diesel", "cng", "electric"], [55, 25, 12, 8])[0]
        else:
            fuel = "electric" if make in ELECTRIC_BIKE_MAKES else "petrol"
        registered = today - timedelta(days=rng.randint(30, 15 * 365))
        policy_type = rng.choices(
            ["comprehensive", "third_party"], [65 if is_car else 35, 35 if is_car else 65]
        )[0]

        roll = rng.random()
        if roll < 0.60:  # active: current policy ends 31-364 days from today
            last_end = today + timedelta(days=rng.randint(31, 364))
        elif roll < 0.75:  # expiring within 30 days
            last_end = today + timedelta(days=rng.randint(0, 30))
        elif roll < 0.90:  # expired 1-700 days ago
            last_end = today - timedelta(days=rng.randint(1, 700))
        else:
            last_end = None  # never insured

        vehicles.append(
            {
                "registration_number": _registration(rng, taken),
                "vehicle_class": "car" if is_car else "bike",
                "make": make,
                "model": rng.choice(catalogue[make]),
                "fuel_type": fuel,
                "registration_date": registered,
                "owner_name": fake.name(),
                "policies": []
                if last_end is None
                else _history(rng, insurers, policy_type, last_end, registered, counter),
            }
        )
    return vehicles


def seed(reset: bool = False, today: date | None = None) -> int:
    """Insert missing vehicles. Returns how many were created."""
    today = today or today_ist()
    created = 0
    with SessionLocal() as db:
        if reset:
            db.execute(delete(VehiclePolicy))
            db.execute(delete(Vehicle))
            db.commit()
        existing = set(db.scalars(select(Vehicle.registration_number)))
        for data in build_vehicles(today):
            if data["registration_number"] in existing:
                continue
            policies = [VehiclePolicy(**p) for p in data.pop("policies")]
            db.add(Vehicle(**data, policies=policies))
            created += 1
        db.commit()
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed vehicle-status-service.")
    parser.add_argument("--reset", action="store_true", help="delete existing data first")
    args = parser.parse_args()
    created = seed(reset=args.reset)
    print(f"vehicle-status-service: {created} vehicle(s) created.")
    print(
        "  demo numbers: "
        + ", ".join(f"{d.registration_number} ({d.status})" for d in DEMO_VEHICLES)
    )


if __name__ == "__main__":
    main()
