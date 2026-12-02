"""Back-office endpoints over all orders. Admins only (gateway AND this router check)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import clients, notify_later, require_admin
from app.clients.services import Clients
from app.database import get_db
from app.domain.state import OrderStatus
from app.schemas import AdminOrderItem, AdminOrderOut, OrderStats
from app.services import admin as service
from insurewise_common.pagination import Page, PageParams

DbDep = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/orders/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=OrderStats, summary="Dashboard numbers")
def stats(db: DbDep) -> OrderStats:
    return service.stats(db)


@router.get("/orders", response_model=Page[AdminOrderItem], summary="All orders, newest first")
def list_orders(
    db: DbDep,
    status: OrderStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[AdminOrderItem]:
    return service.list_orders(db, PageParams(page=page, page_size=page_size), status=status, q=q)


@router.get("/orders/{order_id}", response_model=AdminOrderOut, summary="Any order, with buyer")
def get_order(order_id: str, db: DbDep) -> AdminOrderOut:
    return service.get_order(db, order_id)


@router.post(
    "/orders/{order_id}/cancel",
    response_model=AdminOrderOut,
    summary="Cancel before payment, or free-look refund (same rules as customers)",
)
def cancel_order(
    order_id: str,
    db: DbDep,
    services: Annotated[Clients, Depends(clients)],
    notify: Annotated[Callable[..., None], Depends(notify_later)],
) -> AdminOrderOut:
    return service.cancel(db, order_id, services, notify)
