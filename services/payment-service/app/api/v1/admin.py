"""Back-office endpoints over all payments. Admins only (gateway AND this router check)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.database import get_db
from app.schemas import AdminIntentOut, PaymentStats
from app.services import admin as service
from insurewise_common.pagination import Page, PageParams

DbDep = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/payments/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=PaymentStats, summary="Money received and refunded")
def stats(db: DbDep) -> PaymentStats:
    return service.stats(db)


@router.get("/payments", response_model=Page[AdminIntentOut], summary="All payments, newest first")
def list_payments(
    db: DbDep,
    status: Annotated[str | None, Query(max_length=30)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[AdminIntentOut]:
    return service.list_payments(db, PageParams(page=page, page_size=page_size), status=status, q=q)
