"""Generate the sample policy PDFs and give the demo user (id 1) a saved history.

Usage (from services/policy-analyzer-service):
    .\\.venv\\Scripts\\python.exe -m app.seed            # PDFs + missing demo analyses
    .\\.venv\\Scripts\\python.exe -m app.seed --reset    # wipe this service's table first

Writes the 10 sample PDFs (+ answer keys) to data/sample-policies/ so you can upload them
yourself, then analyses two of them for demo@insurewise.in (user id 1 in auth-service).
"""

import argparse

from sqlalchemy import delete, select

from app.config import SAMPLE_PDF_DIR, get_settings
from app.database import SessionLocal
from app.models import Analysis
from app.samples.build import SAMPLES, build_all, render
from app.services.analysis import analyse, save

DEMO_USER_ID = 1
DEMO_SAMPLES = ("health_02_budget", "motor_01_car_comprehensive")


def seed(reset: bool = False, write_files: bool = True) -> int:
    """Returns the number of analyses created."""
    if write_files:
        build_all(SAMPLE_PDF_DIR)
    settings = get_settings()
    specs = {s.name: s for s in SAMPLES}
    created = 0
    with SessionLocal() as db:
        if reset:
            db.execute(delete(Analysis))
            db.commit()
        for name in DEMO_SAMPLES:
            pdf, _ = render(specs[name])
            report = analyse(pdf, f"{name}.pdf", settings)
            exists = db.scalar(
                select(Analysis.id).where(
                    Analysis.user_id == DEMO_USER_ID, Analysis.file_sha256 == report.file_sha256
                )
            )
            if exists is None:  # idempotent: the PDFs are byte-identical on every build
                save(db, DEMO_USER_ID, report, len(pdf))
                created += 1
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed policy-analyzer-service.")
    parser.add_argument("--reset", action="store_true", help="delete existing analyses first")
    args = parser.parse_args()
    created = seed(reset=args.reset)
    print(f"policy-analyzer-service: {created} demo analysis(es) created.")
    print(f"  sample PDFs to try: {SAMPLE_PDF_DIR}")


if __name__ == "__main__":
    main()
