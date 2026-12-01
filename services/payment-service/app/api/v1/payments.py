"""Payment endpoints.

* ``/api/v1/payments/...``           customers, through the gateway (login required)
* ``/api/v1/internal/payments/...``  order-service only (the gateway never exposes /internal/)
"""

from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import idempotency_key, notifier, require_user, settings_dep, webhook_http
from app.config import Settings
from app.database import get_db
from app.domain.methods import OUTCOMES
from app.models import PaymentIntent
from app.schemas import ConfirmRequest, IntentCreate, IntentOut, MethodOut, RefundCreate, RefundOut
from app.services import dispatcher
from app.services import payments as service
from insurewise_common.notifications import NotificationClient
from insurewise_common.security import CurrentUser

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(require_user)]

public = APIRouter(prefix="/payments", tags=["payments"])
internal = APIRouter(prefix="/internal/payments", tags=["internal"])


# ------------------------------------------------------------------------------ public
@public.get("/methods", response_model=list[MethodOut], summary="Test payment methods")
def methods(_user: UserDep) -> list[MethodOut]:
    return [
        MethodOut(
            id=m.value,
            label=o.label,
            outcome="succeeds" if o.succeeds else f"fails: {o.failure_code}",
        )
        for m, o in OUTCOMES.items()
    ]


@public.get("/intents/{intent_id}", response_model=IntentOut, summary="My payment")
def my_intent(intent_id: str, db: DbDep, user: UserDep) -> IntentOut:
    return service.intent_out(service.get_intent(db, intent_id, user.id))


def _receipt(notify: NotificationClient, intent: PaymentIntent) -> None:
    notify.send(
        "payment_receipt",
        dedupe_key=f"payment_receipt:{intent.public_id}",
        to_email=intent.receipt_email,
        to_name=intent.customer_name,
        user_id=intent.customer_id,
        data={
            "amount_paise": intent.amount_paise,
            "payment_id": intent.public_id,
            "order_ref": intent.order_ref,
            "method": OUTCOMES[intent.payment_method].label,
        },
    )


@public.post("/intents/{intent_id}/confirm", response_model=IntentOut, summary="Pay (simulated)")
def confirm(
    intent_id: str,
    body: ConfirmRequest,
    db: DbDep,
    user: UserDep,
    background: BackgroundTasks,
    settings: Annotated[Settings, Depends(settings_dep)],
    http: Annotated[httpx.Client, Depends(webhook_http)],
    notify: Annotated[NotificationClient, Depends(notifier)],
) -> IntentOut:
    intent, event = service.confirm(db, intent_id, user.id, body.payment_method)
    if event is not None:
        # Try to tell order-service right away, so the customer sees "policy issued" on
        # the next screen. If this fails, the event stays in the outbox and the
        # background dispatcher retries it: nothing is lost.
        dispatcher.deliver(db, http, event, settings)
        if intent.status == "succeeded":
            # Runs after the response is sent: the customer doesn't wait for the email.
            background.add_task(_receipt, notify, intent)
    return service.intent_out(intent)


# ---------------------------------------------------------------------------- internal
@internal.post("/intents", response_model=IntentOut, summary="Create a payment intent")
def create_intent(
    body: IntentCreate,
    response: Response,
    db: DbDep,
    key: Annotated[str, Depends(idempotency_key)],
) -> IntentOut:
    intent, created = service.create_intent(db, body, key)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return service.intent_out(intent)


@internal.get("/intents/{intent_id}", response_model=IntentOut)
def get_intent(intent_id: str, db: DbDep) -> IntentOut:
    return service.intent_out(service.get_intent(db, intent_id))


@internal.post("/intents/{intent_id}/cancel", response_model=IntentOut)
def cancel_intent(intent_id: str, db: DbDep) -> IntentOut:
    return service.intent_out(service.cancel(db, intent_id))


@internal.post(
    "/intents/{intent_id}/refunds",
    response_model=RefundOut,
    status_code=status.HTTP_201_CREATED,
    summary="Refund (all or part of) a payment",
)
def refund(
    intent_id: str,
    body: RefundCreate,
    db: DbDep,
    key: Annotated[str, Depends(idempotency_key)],
) -> RefundOut:
    return service.refund_out(service.refund(db, intent_id, body.amount_paise, body.reason, key))
