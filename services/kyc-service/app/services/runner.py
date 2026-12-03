"""Runs a verification after the HTTP response, in its own database session.

Same pattern as claims-service (ADR 0020): background task in the web process, plus a
start-up sweep that re-runs applications left in ``submitted`` by a stopped process.
"""

import logging
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.catalog import KycStatus
from app.models import KycApplication
from app.services import verification
from insurewise_common.blob import BlobStore
from insurewise_common.clock import utcnow

logger = logging.getLogger(__name__)
STUCK_AFTER = timedelta(minutes=10)


class VerificationRunner:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        model: verification.VisionModel | None,
        store: BlobStore | None,
        settings: Settings,
    ) -> None:
        self._sessions = session_factory
        self._model = model
        self._store = store
        self._settings = settings

    def __call__(self, public_id: str) -> None:
        with self._sessions() as db:
            app = db.scalar(select(KycApplication).where(KycApplication.public_id == public_id))
            if app is None or app.status != KycStatus.SUBMITTED:
                return
            try:
                verification.verify(
                    db, app, model=self._model, store=self._store, settings=self._settings
                )
            except Exception:  # never leave an application unexplained
                logger.exception("kyc verification crashed")
                db.rollback()

    def recover_stuck(self) -> int:
        with self._sessions() as db:
            ids = db.scalars(
                select(KycApplication.public_id).where(
                    KycApplication.status == KycStatus.SUBMITTED,
                    KycApplication.updated_at < utcnow() - STUCK_AFTER,
                )
            ).all()
        for public_id in ids:
            self(public_id)
        return len(ids)
