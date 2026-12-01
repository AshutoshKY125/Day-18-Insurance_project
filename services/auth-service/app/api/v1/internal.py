"""Service-to-service endpoints. The gateway never exposes ``/api/v1/internal/*``.

Example consumer: order-service (Phase 6) asks for a buyer's name and email so the
notification service can address the policy document. Order-service keeps no copy of
user data it does not own.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/users/{user_id}", response_model=UserOut, summary="Look up a user by id")
def get_user(user_id: int, db: Annotated[Session, Depends(get_db)]) -> UserOut:
    return UserOut.model_validate(auth_service.get_user(db, user_id))
