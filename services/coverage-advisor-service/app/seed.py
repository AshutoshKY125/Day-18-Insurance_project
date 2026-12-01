"""Give the demo user (id 1, demo@insurewise.in) one saved plan.

Usage (from services/coverage-advisor-service):
    .\\.venv\\Scripts\\python.exe -m app.seed            # add if missing
    .\\.venv\\Scripts\\python.exe -m app.seed --reset    # wipe this service's table first

Seeding runs without catalogue-service, so the saved plan has no product suggestions.
"""

import argparse

from sqlalchemy import delete, select

from app.database import SessionLocal
from app.models import SavedPlan
from app.schemas import ProfileIn
from app.services.advice import create_plan, save

DEMO_USER_ID = 1
DEMO_PROFILE = ProfileIn.model_validate(ProfileIn.model_config["json_schema_extra"]["example"])


def seed(reset: bool = False) -> int:
    with SessionLocal() as db:
        if reset:
            db.execute(delete(SavedPlan))
            db.commit()
        if db.scalar(select(SavedPlan.id).where(SavedPlan.user_id == DEMO_USER_ID)):
            return 0
        save(db, DEMO_USER_ID, DEMO_PROFILE, create_plan(DEMO_PROFILE))
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed coverage-advisor-service.")
    parser.add_argument("--reset", action="store_true", help="delete existing plans first")
    args = parser.parse_args()
    print(f"coverage-advisor-service: {seed(reset=args.reset)} demo plan(s) created.")


if __name__ == "__main__":
    main()
