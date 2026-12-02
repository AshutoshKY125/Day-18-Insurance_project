"""Back-office endpoint about users. Admins only (gateway AND this router check)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.database import get_db
from app.schemas import UserStats
from app.services import admin as service

router = APIRouter(prefix="/auth/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=UserStats, summary="User counts and newest sign-ups")
def stats(db: Annotated[Session, Depends(get_db)]) -> UserStats:
    return service.stats(db)
