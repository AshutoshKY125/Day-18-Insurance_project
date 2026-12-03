"""Customer endpoints (via the gateway, login required) and the payment webhook."""

import json
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import (
    clients,
    get_blob_store,
    idempotency_key,
    notify_later,
    pdf_response,
    require_user,
    settings_dep,
)
from app.clients.services import Clients
from app.config import Settings
from app.database import get_db
from app.schemas import OrderCreate, OrderListItem, OrderOut
from app.services import documents
from app.services import orders as service
from insurewise_common.blob import BlobStore
from insurewise_common.errors import BadRequestError
from insurewise_common.pagination import Page, PageParams
from insurewise_common.security import CurrentUser
from insurewise_common.webhooks import SIGNATURE_HEADER, verify

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(require_user)]
ClientsDep = Annotated[Clients, Depends(clients)]
NotifyDep = Annotated[Callable[..., None], Depends(notify_later)]
StoreDep = Annotated[BlobStore | None, Depends(get_blob_store)]

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post(
    "",
    response_model=OrderOut,
    summary="Buy a policy: create an order and start its payment",
    responses={
        201: {"description": "Order created"},
        200: {"description": "Same Idempotency-Key and body: the existing order"},
        422: {"description": "AGE_MISMATCH, NOMINEE_REQUIRED, IDEMPOTENCY_KEY_REUSED, "
              "or a code from catalogue-service"},
        503: {"description": "CATALOGUE_UNAVAILABLE: cannot price the policy right now"},
    },
)  # fmt: skip
def create_order(
    body: OrderCreate,
    response: Response,
    db: DbDep,
    user: UserDep,
    services: ClientsDep,
    key: Annotated[str, Depends(idempotency_key)],
) -> OrderOut:
    order, created = service.create(db, user.id, body, key, services)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return service.to_out(order)


@router.get("", response_model=Page[OrderListItem], summary="My orders")
def list_orders(
    db: DbDep,
    user: UserDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[OrderListItem]:
    return service.list_for_user(db, user.id, PageParams(page=page, page_size=page_size))


@router.get("/{order_id}", response_model=OrderOut, summary="One order, with its history")
def get_order(order_id: str, db: DbDep, user: UserDep) -> OrderOut:
    return service.get(db, user.id, order_id)


@router.get(
    "/{order_id}/document",
    summary="Download the policy certificate (PDF) of an issued policy",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "The policy certificate"},
        409: {"description": "POLICY_NOT_ISSUED: only active policies have a document"},
    },
)
def policy_document(order_id: str, db: DbDep, user: UserDep, store: StoreDep) -> Response:
    order = service.owned(db, user.id, order_id)
    return pdf_response(documents.file_name(order), documents.document_for(order, store))


@router.post("/{order_id}/payment", response_model=OrderOut, summary="Start or retry the payment")
def retry_payment(order_id: str, db: DbDep, user: UserDep, services: ClientsDep) -> OrderOut:
    return service.to_out(service.retry_payment(db, user.id, order_id, services))


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    summary="Cancel before payment, or within the free-look period for a refund",
)
def cancel_order(
    order_id: str, db: DbDep, user: UserDep, services: ClientsDep, notify: NotifyDep
) -> OrderOut:
    return service.to_out(service.cancel(db, user.id, order_id, services, notify))


# ------------------------------------------------------------------------------ webhook
webhook_router = APIRouter(prefix="/internal", tags=["internal"])


@webhook_router.post("/payment-events", summary="Signed payment events from payment-service")
async def payment_events(
    request: Request,
    db: DbDep,
    services: ClientsDep,
    notify: NotifyDep,
    settings: Annotated[Settings, Depends(settings_dep)],
) -> dict[str, str]:
    """Authenticated by the HMAC signature (like real gateway webhooks), not by our key.

    ``async def`` because the RAW body bytes are needed: the signature covers the exact
    bytes sent, and parsing then re-serialising JSON could change them.
    """
    body = await request.body()
    verify(
        body,
        request.headers.get(SIGNATURE_HEADER),
        settings.payment_webhook_secret.get_secret_value(),
    )
    try:
        event = json.loads(body)
    except ValueError as exc:
        raise BadRequestError("Webhook body is not JSON.", code="INVALID_EVENT") from exc
    outcome = await run_in_threadpool(service.handle_payment_event, db, event, services, notify)
    return {"received": event.get("id", ""), "outcome": outcome}
