"""Payment use cases: create, confirm, cancel, refund. Every write is idempotent."""

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.methods import OUTCOMES, TestMethod
from app.models import OutboxEvent, PaymentIntent, Refund, new_id
from app.schemas import IntentCreate, IntentOut, RefundOut
from insurewise_common.clock import utcnow
from insurewise_common.errors import ConflictError, NotFoundError, ValidationFailedError

logger = logging.getLogger(__name__)


def intent_out(intent: PaymentIntent) -> IntentOut:
    return IntentOut(
        id=intent.public_id,
        order_ref=intent.order_ref,
        amount_paise=intent.amount_paise,
        currency=intent.currency,
        status=intent.status,
        payment_method=intent.payment_method,
        failure_code=intent.failure_code,
        refunded_paise=intent.refunded_paise,
        created_at=intent.created_at,
    )


def create_intent(
    db: Session, data: IntentCreate, idempotency_key: str
) -> tuple[PaymentIntent, bool]:
    """Create an intent, or return the one already created with this key. (intent, created)

    Reusing a key with DIFFERENT data is a client bug (it would silently charge the wrong
    amount), so it is rejected instead of returning the old intent.
    """
    existing = db.scalar(
        select(PaymentIntent).where(PaymentIntent.idempotency_key == idempotency_key)
    )
    if existing is not None:
        if (existing.order_ref, existing.amount_paise) != (data.order_ref, data.amount_paise):
            raise ValidationFailedError(
                "This Idempotency-Key was already used for a different payment.",
                code="IDEMPOTENCY_KEY_REUSED",
            )
        return existing, False
    intent = PaymentIntent(idempotency_key=idempotency_key, **data.model_dump())
    db.add(intent)
    try:
        db.commit()
    except IntegrityError:  # a concurrent request with the same key won the race
        db.rollback()
        return create_intent(db, data, idempotency_key)
    return intent, True


def get_intent(db: Session, public_id: str, customer_id: int | None = None) -> PaymentIntent:
    intent = db.scalar(select(PaymentIntent).where(PaymentIntent.public_id == public_id))
    # Customers may only see their own intents (404, not 403, for anyone else's).
    if intent is None or (customer_id is not None and intent.customer_id != customer_id):
        raise NotFoundError("Payment not found.", code="PAYMENT_NOT_FOUND")
    return intent


def _event(
    intent: PaymentIntent, event_type: str, failure_message: str | None = None
) -> OutboxEvent:
    event_id = new_id("evt")  # generated here so it can go inside the payload too
    payload = {
        "id": event_id,
        "type": event_type,
        "created_at": utcnow().isoformat(),
        "data": {
            "intent_id": intent.public_id,
            "order_ref": intent.order_ref,
            "amount_paise": intent.amount_paise,
            "status": intent.status,
            "payment_method": intent.payment_method,
            "failure_code": intent.failure_code,
            "failure_message": failure_message,
        },
    }
    return OutboxEvent(event_id=event_id, event_type=event_type, payload=payload)


def confirm(
    db: Session, public_id: str, customer_id: int, method: TestMethod
) -> tuple[PaymentIntent, OutboxEvent | None]:
    """Run the (simulated) payment. Returns (intent, new outbox event or None).

    Idempotent by STATE: confirming an already-succeeded intent (double click, network
    retry) returns it unchanged and charges nothing again.
    """
    intent = get_intent(db, public_id, customer_id)
    if intent.status == "succeeded":
        return intent, None
    if intent.status != "requires_payment":
        raise ConflictError(
            f"This payment is {intent.status} and cannot be paid. Start a new payment.",
            code="PAYMENT_NOT_PAYABLE",
        )

    outcome = OUTCOMES[method]
    intent.payment_method = method.value
    if outcome.succeeds:
        intent.status = "succeeded"
        intent.succeeded_at = utcnow()
        event = _event(intent, "payment.succeeded")
    else:
        intent.status = "failed"
        intent.failure_code = outcome.failure_code
        event = _event(intent, "payment.failed", outcome.failure_message)
    db.add(event)
    # ONE commit for both the status change and its event: the transactional outbox.
    db.commit()
    logger.info("payment confirmed", extra={"intent": intent.public_id, "status": intent.status})
    return intent, event


def cancel(db: Session, public_id: str) -> PaymentIntent:
    """Called by order-service when the customer cancels before paying."""
    intent = get_intent(db, public_id)
    if intent.status == "requires_payment":
        intent.status = "canceled"
        db.commit()
    return intent


def refund(
    db: Session, public_id: str, amount_paise: int, reason: str, idempotency_key: str
) -> Refund:
    existing = db.scalar(select(Refund).where(Refund.idempotency_key == idempotency_key))
    if existing is not None:
        return existing  # the same refund request arrived twice: refund once
    intent = get_intent(db, public_id)
    if intent.status not in ("succeeded", "partially_refunded"):
        raise ConflictError("Only a successful payment can be refunded.", code="NOT_REFUNDABLE")
    remaining = intent.amount_paise - intent.refunded_paise
    if amount_paise > remaining:
        raise ValidationFailedError(
            "Refund is larger than the amount still refundable.",
            code="REFUND_TOO_LARGE",
            details={"refundable_paise": remaining},
        )
    record = Refund(
        idempotency_key=idempotency_key, intent=intent, amount_paise=amount_paise, reason=reason
    )
    intent.refunded_paise += amount_paise
    intent.status = (
        "refunded" if intent.refunded_paise == intent.amount_paise else "partially_refunded"
    )
    db.add(record)
    db.commit()
    return record


def refund_out(record: Refund) -> RefundOut:
    return RefundOut(
        id=record.public_id,
        intent_id=record.intent.public_id,
        amount_paise=record.amount_paise,
        status=record.status,
        created_at=record.created_at,
    )
