"""Fill catalogue-service with 12 fictional insurers and 60 products.

Usage (from services/catalogue-service):
    .\\.venv\\Scripts\\python.exe -m app.seed            # add what is missing
    .\\.venv\\Scripts\\python.exe -m app.seed --reset    # wipe this service's tables first

Insurers come from the shared fixture ``data/fixtures/insurers.json`` (vehicle-status
uses the same file). Products are generated from templates with seeded randomness, so
every machine gets the same 60 products with the same slugs.
"""

import argparse
import json
import random
import re
from typing import Any

from sqlalchemy import delete, select

from app.config import FIXTURES_DIR
from app.database import SessionLocal
from app.domain.enums import (
    Category,
    InsurerKind,
    MotorAddon,
    PayoutOption,
    PlanType,
    RoomRent,
    TermRider,
)
from app.domain.features import parse_features
from app.models import Insurer, Product
from app.services.pricing import PAISE_PER_LAKH, indicative_premium

SEED = 42
RUPEE = 100  # paise


def load_insurers() -> list[dict[str, Any]]:
    data = json.loads((FIXTURES_DIR / "insurers.json").read_text(encoding="utf-8"))
    return data["insurers"]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ------------------------------------------------------------------- product templates
def _health(rng: random.Random, short: str, plan: PlanType, specialist: bool) -> dict:
    senior = plan is PlanType.SENIOR_CITIZEN
    family = plan is PlanType.FAMILY_FLOATER
    features = {
        "room_rent": rng.choice(
            [RoomRent.NO_LIMIT, RoomRent.SINGLE_PRIVATE_ROOM]
            + ([RoomRent.ONE_PERCENT_OF_SI] * (2 if senior else 1))
        ),
        "copay_percent": rng.choice([20, 30]) if senior else rng.choice([0, 0, 0, 10]),
        "initial_waiting_days": 30,
        "ped_waiting_months": rng.choice([12, 24, 36] if specialist else [24, 36, 48]),
        "specific_illness_waiting_months": rng.choice([12, 24]),
        "restoration": rng.random() < (0.8 if specialist else 0.6),
        "no_claim_bonus_percent": rng.choice([10, 20, 50, 100]),
        "maternity_cover": family and rng.random() < 0.5,
        "pre_hospitalisation_days": rng.choice([30, 60]),
        "post_hospitalisation_days": rng.choice([60, 90, 180]),
        "max_adults": 2 if family else 1,
        "max_children": 4 if family else 0,
    }
    names = {
        PlanType.INDIVIDUAL: "Arogya Secure",
        PlanType.FAMILY_FLOATER: "Family Shield",
        PlanType.SENIOR_CITIZEN: "Senior Care",
    }
    return {
        "name": f"{short} {names[plan]}",
        "category": Category.HEALTH,
        "plan_type": plan,
        "description": (
            "Cashless hospitalisation cover for "
            + ("your whole family under one shared sum insured." if family else "")
            + ("people aged 60 and above, with simpler medical checks." if senior else "")
            + (
                "one person, with cover that grows with every claim-free year."
                if not (family or senior)
                else ""
            )
        ),
        "base_rate": rng.randint(140_000, 190_000),  # Rs 1,400-1,900 per lakh at age 30
        "min_cover_paise": 3 * PAISE_PER_LAKH if not family else 5 * PAISE_PER_LAKH,
        "max_cover_paise": 25 * PAISE_PER_LAKH if senior else 100 * PAISE_PER_LAKH,
        "min_entry_age": 60 if senior else 18,
        "max_entry_age": 80 if senior else 65,
        "features": features,
    }


def _motor(rng: random.Random, short: str, category: Category, plan: PlanType) -> dict:
    car = category is Category.MOTOR_CAR
    if plan is PlanType.THIRD_PARTY:
        addons: list[MotorAddon] = []
    else:
        pool = [MotorAddon.ZERO_DEPRECIATION, MotorAddon.ENGINE_PROTECTION, MotorAddon.CONSUMABLES]
        addons = [a for a in pool if rng.random() < 0.75] + [MotorAddon.ROADSIDE_ASSISTANCE]
    vehicle = "Car" if car else "Two-Wheeler"
    label = {
        PlanType.COMPREHENSIVE: "Protect Comprehensive",
        PlanType.THIRD_PARTY: "Third-Party Liability",
        PlanType.OWN_DAMAGE: "Own-Damage Cover",
    }[plan]
    descriptions = {
        PlanType.COMPREHENSIVE: "Covers damage you cause to others AND repairs your own vehicle.",
        PlanType.THIRD_PARTY: "The legal minimum: pays for damage or injury you cause to others.",
        PlanType.OWN_DAMAGE: "Repairs to your own vehicle, for owners who already hold "
        "long-term third-party cover.",
    }
    idv_cover = plan is not PlanType.THIRD_PARTY
    return {
        "name": f"{short} {vehicle} {label}",
        "category": category,
        "plan_type": plan,
        "description": descriptions[plan],
        # Own-damage rate as basis points of IDV: 1.5-2.3% for cars, 1.5-2.2% for bikes.
        "base_rate": (rng.randint(150, 230) if car else rng.randint(150, 220)) if idv_cover else 0,
        "min_cover_paise": (1 * PAISE_PER_LAKH if car else 15_000 * RUPEE) if idv_cover else 0,
        "max_cover_paise": (50 * PAISE_PER_LAKH if car else 5 * PAISE_PER_LAKH) if idv_cover else 0,
        "min_entry_age": None,
        "max_entry_age": None,
        "features": {
            "available_addons": addons,
            "compulsory_deductible_paise": (1_000 if car else 100) * RUPEE,
            "owner_pa_cover_paise": 15 * PAISE_PER_LAKH,
            "cashless_claims": idv_cover,
            "claim_intimation_hours": rng.choice([24, 48]),
        },
    }


def _term(rng: random.Random, short: str, variant: str) -> dict:
    rop = variant == "Term Plus Return"
    lite = variant == "eTerm Lite"
    riders = [r for r in TermRider if rng.random() < 0.6]
    payouts = [PayoutOption.LUMP_SUM] + [
        p
        for p in (PayoutOption.MONTHLY_INCOME, PayoutOption.LUMP_SUM_PLUS_INCOME)
        if rng.random() < 0.5
    ]
    base = rng.randint(11_000, 14_000)  # Rs 110-140 per lakh per year at age 30
    return {
        "name": f"{short} {variant}",
        "category": Category.TERM_LIFE,
        "plan_type": PlanType.RETURN_OF_PREMIUM if rop else PlanType.LEVEL_TERM,
        "description": (
            "Pure life cover at a low price: your family receives the full cover amount "
            "if you die during the term."
            if not rop
            else "Life cover that refunds the premiums you paid if you outlive the term. "
            "Costs much more than pure term cover."
        ),
        "base_rate": int(base * (2.4 if rop else 1.15 if lite else 1.0)),
        "min_cover_paise": (10 if lite else 25) * PAISE_PER_LAKH,
        "max_cover_paise": (100 if lite else 1_000) * PAISE_PER_LAKH,
        "min_entry_age": 18,
        "max_entry_age": 55 if lite else 65,
        "features": {
            "max_maturity_age": rng.choice([70, 75] if lite else [75, 85, 99]),
            "riders": riders,
            "payout_options": payouts,
            "return_of_premium": rop,
        },
    }


TERM_VARIANTS = ("Smart Term", "Term Max", "Term Plus Return", "eTerm Lite")


def build_products(insurers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic product list (pure: no database access)."""
    rng = random.Random(SEED)
    products: list[dict[str, Any]] = []
    for ins in insurers:
        kind, short = InsurerKind(ins["kind"]), ins["short_name"]
        specialist = kind is InsurerKind.HEALTH
        if kind in (InsurerKind.GENERAL, InsurerKind.HEALTH):
            products.append(_health(rng, short, PlanType.INDIVIDUAL, specialist))
            products.append(_health(rng, short, PlanType.FAMILY_FLOATER, specialist))
            if specialist:
                products.append(_health(rng, short, PlanType.SENIOR_CITIZEN, specialist))
        if kind is InsurerKind.GENERAL:
            for plan in (PlanType.COMPREHENSIVE, PlanType.THIRD_PARTY, PlanType.OWN_DAMAGE):
                products.append(_motor(rng, short, Category.MOTOR_CAR, plan))
            for plan in (PlanType.COMPREHENSIVE, PlanType.THIRD_PARTY):
                products.append(_motor(rng, short, Category.MOTOR_BIKE, plan))
        if kind is InsurerKind.LIFE:
            products.extend(_term(rng, short, variant) for variant in TERM_VARIANTS)
        for product in products:
            product.setdefault("insurer_slug", ins["slug"])
    for product in products:
        product["slug"] = slugify(product["name"])
        product["rating_x10"] = rng.randint(36, 49)
    return products


def seed(reset: bool = False) -> tuple[int, int]:
    """Insert missing insurers and products. Returns (insurers_created, products_created)."""
    insurers_created = products_created = 0
    with SessionLocal() as db:
        if reset:
            db.execute(delete(Product))
            db.execute(delete(Insurer))
            db.commit()

        insurer_data = load_insurers()
        by_slug = {i.slug: i for i in db.scalars(select(Insurer))}
        for data in insurer_data:
            if data["slug"] in by_slug:
                continue
            fields = {k: v for k, v in data.items() if k != "policy_prefix"}
            insurer = Insurer(**fields)
            db.add(insurer)
            by_slug[insurer.slug] = insurer
            insurers_created += 1
        db.flush()

        existing = set(db.scalars(select(Product.slug)))
        for data in build_products(insurer_data):
            if data["slug"] in existing:
                continue
            features = parse_features(data["category"], data["features"])  # validate
            product = Product(
                insurer_id=by_slug[data.pop("insurer_slug")].id,
                indicative_premium_paise=0,
                **{**data, "features": features.model_dump(mode="json")},
            )
            product.indicative_premium_paise = indicative_premium(product, features)
            db.add(product)
            products_created += 1
        db.commit()
    return insurers_created, products_created


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed catalogue-service.")
    parser.add_argument("--reset", action="store_true", help="delete existing data first")
    args = parser.parse_args()
    insurers, products = seed(reset=args.reset)
    print(f"catalogue-service: {insurers} insurer(s), {products} product(s) created.")


if __name__ == "__main__":
    main()
