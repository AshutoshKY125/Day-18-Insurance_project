"""Fill auth-service's database with reproducible demo users.

Usage (from services/auth-service):
    .\\.venv\\Scripts\\python.exe -m app.seed            # add missing users
    .\\.venv\\Scripts\\python.exe -m app.seed --reset    # wipe this service's tables first

Every demo user's password is ``Password@123``. User ids 1..50 are stable because the
generator is seeded. Later services (orders, payments) use ids from this range.
"""

import argparse
import random
from datetime import timedelta

from faker import Faker
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import RefreshToken, User, UserRole
from app.services.passwords import hash_password
from insurewise_common.db import utcnow

SEED = 42
TOTAL_USERS = 50
DEMO_PASSWORD = "Password@123"  # noqa: S105 - documented demo credential, not a real secret

FIXED_USERS = [
    {"email": "demo@insurewise.in", "full_name": "Demo Customer", "role": UserRole.CUSTOMER},
    {"email": "admin@insurewise.in", "full_name": "Platform Admin", "role": UserRole.ADMIN},
]


def _indian_mobile(rng: random.Random) -> str:
    """Indian mobile numbers are 10 digits starting with 6, 7, 8 or 9."""
    return rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))


def build_users() -> list[dict]:
    """Deterministic list of user dicts (no database access, so it is easy to test)."""
    rng = random.Random(SEED)
    fake = Faker("en_IN")
    fake.seed_instance(SEED)

    users = [dict(u, phone=_indian_mobile(rng)) for u in FIXED_USERS]
    seen = {u["email"] for u in users}
    while len(users) < TOTAL_USERS:
        # NOTE: the ORDER of rng/fake calls defines the dataset. Reordering them changes
        # every generated user, so append new random fields at the end only.
        first, last = fake.first_name(), fake.last_name()
        number = rng.randint(1, 99)
        domain = rng.choice(["gmail.com", "yahoo.co.in", "outlook.com"])
        email = f"{first}.{last}{number}@{domain}".lower()
        if email in seen:
            continue
        seen.add(email)
        users.append(
            {
                "email": email,
                "full_name": f"{first} {last}",
                "role": UserRole.CUSTOMER,
                "phone": _indian_mobile(rng) if rng.random() < 0.85 else None,
                "days_ago": rng.randint(1, 540),
            }
        )
    # Explicit, stable ids: other services' seeds (orders, payments) refer to users 1..50.
    for user_id, user in enumerate(users, start=1):
        user["id"] = user_id
    return users


def _sync_postgres_sequence(db: Session) -> None:
    """After inserting explicit ids, move Postgres's id counter past them.

    PostgreSQL hands out ids from a *sequence* that does not notice rows inserted with
    explicit ids, so the next sign-up would get id 1 and fail with a duplicate key.
    SQLite simply uses MAX(id) + 1, so it needs nothing.
    """
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            text(
                "SELECT setval(pg_get_serial_sequence('users', 'id'), "
                "COALESCE((SELECT MAX(id) FROM users), 1))"
            )
        )


def seed(reset: bool = False) -> int:
    """Insert missing demo users. Returns the number of users created."""
    created = 0
    with SessionLocal() as db:
        if reset:
            db.execute(delete(RefreshToken))
            db.execute(delete(User))
            db.commit()

        existing_emails = set(db.scalars(select(User.email)))
        existing_ids = set(db.scalars(select(User.id)))
        for data in build_users():
            if data["email"] in existing_emails or data["id"] in existing_ids:
                continue  # idempotent: running twice never duplicates
            joined = utcnow() - timedelta(days=data.get("days_ago", 600))
            db.add(
                User(
                    id=data["id"],
                    email=data["email"],
                    full_name=data["full_name"],
                    phone=data["phone"],
                    role=data["role"],
                    # Each user gets its own hash (own random salt), as in real life.
                    password_hash=hash_password(DEMO_PASSWORD),
                    created_at=joined,
                    updated_at=joined,
                )
            )
            created += 1
        db.flush()
        _sync_postgres_sequence(db)
        db.commit()
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed auth-service with demo users.")
    parser.add_argument("--reset", action="store_true", help="delete existing users first")
    args = parser.parse_args()

    created = seed(reset=args.reset)
    print(f"auth-service: {created} user(s) created.")
    print(f"  demo logins: demo@insurewise.in / admin@insurewise.in  password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
