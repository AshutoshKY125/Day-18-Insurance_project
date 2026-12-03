"""Internal endpoints for other InsureWise services (never exposed by the gateway)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import PolicySnapshot
from app.services import orders as service

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get(
    "/policies/{order_id}",
    response_model=PolicySnapshot,
    summary="Policy facts of one order, for claim checks",
    responses={404: {"description": "ORDER_NOT_FOUND"}},
)
def policy_snapshot(order_id: str, db: Annotated[Session, Depends(get_db)]) -> PolicySnapshot:
    return service.policy_snapshot(db, order_id)
