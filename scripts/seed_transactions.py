"""Create demo orders, payments and emails THROUGH THE RUNNING SERVICES.

Why not a seed.py per service, as before? Orders, payments and notifications live in three
databases that must agree with each other (every issued order needs a matching successful
payment and a "policy issued" email). Writing three databases separately would mean
duplicating business rules in a script, and they would drift apart. Calling the real APIs
creates data exactly as production would, consistent by construction.

Calls go straight to the services with the internal key (like service-to-service traffic),
not through the gateway, so the public rate limits don't slow seeding down.

Usage (services must be running; see scripts/seed-transactions.ps1):
    services\\order-service\\.venv\\Scripts\\python.exe scripts\\seed_transactions.py [--count 100]

Idempotent: each order uses the Idempotency-Key "seed-order-NNN", so a second run returns
the existing orders instead of creating new ones.
"""

import argparse
import random
from collections import Counter
from datetime import date
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
ORDERS = "http://127.0.0.1:8006"
PAYMENTS = "http://127.0.0.1:8007"
SEED = 42


def read_internal_key() -> str:
    for line in (REPO_ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("INTERNAL_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("INTERNAL_API_KEY not found in .env: run scripts/setup.ps1 first")


def dob(age: int) -> str:
    """1 January has always passed, so this person is exactly ``age`` today."""
    return date(date.today().year - age, 1, 1).isoformat()


def order_body(rng: random.Random) -> dict:
    age = rng.randint(24, 45)
    proposer = {"full_name": "Seed Customer", "date_of_birth": dob(age), "phone": "9876543210"}
    kind = rng.choices(
        ["health_family", "health_single", "term", "car", "bike"], [30, 20, 25, 15, 10]
    )[0]
    if kind == "health_family":
        return {
            "product_slug": rng.choice(
                ["suraksha-family-shield", "prithvi-family-shield", "arogya-plus-family-shield"]
            ),
            "quote": {
                "category": "health",
                "eldest_member_age": age + rng.randint(0, 3),
                "adults": 2,
                "children": rng.randint(0, 2),
                "sum_insured_paise": rng.choice([10, 15, 20]) * 10**7,
            },
            "proposer": proposer,
        }
    if kind == "health_single":
        return {
            "product_slug": rng.choice(["prithvi-arogya-secure", "jeevani-arogya-secure"]),
            "quote": {
                "category": "health",
                "eldest_member_age": age,
                "adults": 1,
                "children": 0,
                "sum_insured_paise": rng.choice([5, 10]) * 10**7,
            },
            "proposer": proposer,
        }
    if kind == "term":
        return {
            "product_slug": rng.choice(
                ["abhay-life-smart-term", "vishwas-life-smart-term", "dhruv-life-smart-term"]
            ),
            "quote": {
                "category": "term_life",
                "age": age,
                "cover_paise": rng.choice([50, 100, 150]) * 10**7,
                "term_years": min(30, 75 - age),
                "smoker": rng.random() < 0.15,
            },
            "proposer": proposer,
            "nominee": {"full_name": "Seed Nominee", "relationship": "spouse"},
        }
    car = kind == "car"
    car_slug = "suraksha-car-protect-comprehensive"
    bike_slug = "raksha-shield-two-wheeler-protect-comprehensive"
    return {
        "product_slug": car_slug if car else bike_slug,
        "quote": {"category": "motor_car" if car else "motor_bike",
                  "idv_paise": rng.choice([4, 6, 8]) * 10**7 if car else rng.choice([6, 8]) * 10**6,
                  "vehicle_age_years": rng.randint(0, 6), "engine_cc": 1197 if car else 125,
                  "ncb_percent": rng.choice([0, 20, 25])},
        "proposer": proposer,
        "vehicle_registration_number": f"MH{rng.randint(1, 50):02d}SD{rng.randint(1, 9999):04d}",
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed orders/payments through the APIs.")
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()

    key = read_internal_key()
    rng = random.Random(SEED)
    outcomes: Counter[str] = Counter()
    with httpx.Client(headers={"X-Internal-Key": key}, timeout=15) as http:

        def pay(intent_id: str, user: dict, method: str) -> None:
            http.post(
                f"{PAYMENTS}/api/v1/payments/intents/{intent_id}/confirm",
                json={"payment_method": method},
                headers=user,
            )

        for i in range(1, args.count + 1):
            user = {"X-User-Id": str(rng.randint(1, 50))}
            body = order_body(rng)
            scenario = rng.choices(["paid", "failed_then_paid", "failed", "pending", "cancelled"],
                                   [70, 10, 8, 7, 5])[0]  # fmt: skip
            response = http.post(
                f"{ORDERS}/api/v1/orders",
                json=body,
                headers=user | {"Idempotency-Key": f"seed-order-{i:03d}"},
            )
            if response.status_code == 200:
                outcomes["already existed"] += 1
                continue
            if response.status_code != 201:
                outcomes[f"rejected {response.json()['error']['code']}"] += 1
                continue
            order = response.json()
            intent = order["payment"]["intent_id"]
            if scenario in ("paid", "failed_then_paid", "failed"):
                pay(
                    intent, user, "card_test_declined" if scenario != "paid" else "upi_test_success"
                )
            if scenario == "failed_then_paid":
                retried = http.post(
                    f"{ORDERS}/api/v1/orders/{order['id']}/payment", headers=user
                ).json()
                pay(retried["payment"]["intent_id"], user, "card_test_success")
            if scenario == "cancelled":
                http.post(f"{ORDERS}/api/v1/orders/{order['id']}/cancel", headers=user)
            final = http.get(f"{ORDERS}/api/v1/orders/{order['id']}", headers=user).json()
            outcomes[final["status"]] += 1

    print(f"transactions: {sum(outcomes.values())} orders processed")
    for outcome, count in sorted(outcomes.items()):
        print(f"  {outcome:24} {count}")


if __name__ == "__main__":
    main()
