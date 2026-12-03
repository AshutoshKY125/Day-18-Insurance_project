"""Runs an assessment after the HTTP response, in its own database session.

A model call takes 10-60 seconds, far too long to keep the customer waiting, so submitting
answers at once (202) and the assessment runs as a FastAPI background task. The claim shows
``submitted`` meanwhile and the officer's queue picks it up when it is ready.

Trade-off (ADR 0020): background tasks live in the web process. If the process stops mid-
assessment the claim stays ``submitted``; ``recover_stuck`` re-runs such claims at start-up.
A job queue (Redis Streams, Celery) would be the production upgrade.
"""

import logging
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.services import CatalogueClient
from app.config import Settings
from app.domain.state import ClaimStatus
from app.models import Claim
from app.ports import ChatModel
from app.services import assessment
from insurewise_common.clock import utcnow

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=10)


class AssessmentRunner:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        model: ChatModel | None,
        catalogue: CatalogueClient,
        settings: Settings,
    ) -> None:
        self._sessions = session_factory
        self._model = model
        self._catalogue = catalogue
        self._settings = settings

    def __call__(self, claim_public_id: str) -> None:
        with self._sessions() as db:
            claim = db.scalar(select(Claim).where(Claim.public_id == claim_public_id))
            if claim is None or claim.status != ClaimStatus.SUBMITTED:
                return
            claim.ai_status = "running"
            db.commit()
            try:
                assessment.assess(
                    db, claim, model=self._model, catalogue=self._catalogue, settings=self._settings
                )
            except Exception:  # never let a background failure leave the claim unexplained
                logger.exception("assessment crashed")
                db.rollback()

    def recover_stuck(self) -> int:
        """Re-run claims left in ``submitted`` by a stopped process."""
        with self._sessions() as db:
            cutoff = utcnow() - STUCK_AFTER
            ids = db.scalars(
                select(Claim.public_id).where(
                    Claim.status == ClaimStatus.SUBMITTED, Claim.updated_at < cutoff
                )
            ).all()
        for public_id in ids:
            self(public_id)
        return len(ids)
