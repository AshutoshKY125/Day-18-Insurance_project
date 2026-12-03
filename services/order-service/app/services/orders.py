"""Order use cases: create, pay (retry), cancel / free-look refund, and payment events.

Notifications are passed in as ``notify(template, **kwargs)`` and are only *scheduled*
here. The API layer runs them after the response (fire-and-forget), so a slow email
service never slows down or breaks a purchase.
"""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients.services import Clients
from app.domain import policy
from app.domain.state import STATUS_LABELS, OrderStatus, Trigger, can, next_status
from app.models import Order, OrderEvent, ProcessedEvent
from app.schemas import (
    HistoryItem,
    OrderCreate,
    OrderListItem,
    OrderOut,
    PaymentInfo,
    PolicyInfo,
    PolicySnapshot,
    PriceLine,
    PriceOut,
    ProductSnapshot,
)
from insurewise_common.clock import today_ist, utcnow
from insurewise_common.errors import ConflictError, NotFoundError, ValidationFailedError
from insurewise_common.money import format_inr
from insurewise_common.pagination import Page, PageParams

logger = logging.getLogger(__name__)

Notify = Callable[..., None]


# ------------------------------------------------------------------------------ helpers
def _request_hash(body: OrderCreate) -> str:
    """Fingerprint of the request, to detect an Idempotency-Key reused for different data."""
    canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _move(order: Order, trigger: Trigger, note: str) -> None:
    """Apply a state-machine transition and record it in the audit history."""
    new = next_status(order.status, trigger)
    order.history.append(OrderEvent(from_status=order.status, to_status=new, note=note))
    order.status = new


def owned(db: Session, user_id: int, public_id: str) -> Order:
    """The user's order, or 404 (also when it belongs to someone else: no existence leak)."""
    order = db.scalar(select(Order).where(Order.public_id == public_id))
    if order is None or order.user_id != user_id:
        raise NotFoundError("Order not found.", code="ORDER_NOT_FOUND")
    return order


def _check_eligibility(body: OrderCreate, quote: dict[str, Any]) -> None:
    """Rules that depend on BOTH the proposer and the quoted product."""
    category = quote["category"]
    age = policy.age_on(body.proposer.date_of_birth, today_ist())
    if category == "term_life":
        # The premium was calculated for the age in the quote. A different real age is
        # "age misstatement", a classic reason for claim disputes, so stop it at the door.
        if body.quote.get("age") != age:
            raise ValidationFailedError(
                f"The quote is for age {body.quote.get('age')} but the date of birth gives {age}.",
                code="AGE_MISMATCH",
            )
        if body.nominee is None:
            raise ValidationFailedError(
                "A nominee is required for life insurance.", code="NOMINEE_REQUIRED"
            )
    if category == "health" and body.quote.get("eldest_member_age", 0) < age:
        raise ValidationFailedError(
            "The eldest insured member cannot be younger than the proposer.",
            code="AGE_MISMATCH",
        )
    if category.startswith("motor") and not body.vehicle_registration_number:
        raise ValidationFailedError(
            "The vehicle registration number is required.", code="VEHICLE_NUMBER_REQUIRED"
        )


def _start_payment(db: Session, order: Order, clients: Clients) -> None:
    """Create a payment intent for the order's current attempt (or leave it unset)."""
    order.payment_attempts += 1
    intent = clients.payments.create_intent(
        {
            "order_ref": order.public_id,
            "customer_id": order.user_id,
            "customer_name": order.buyer_name,
            "receipt_email": order.buyer_email,
            "amount_paise": order.total_premium_paise,
            "description": order.product_name,
        },
        # One key per attempt: a network retry of THIS attempt reuses the intent, while a
        # deliberate retry after a failed payment gets a fresh one.
        idempotency_key=f"{order.public_id}-attempt-{order.payment_attempts}",
    )
    order.payment_intent_id = intent["id"] if intent else None
    db.commit()


# --------------------------------------------------------------------------- use cases
def create(
    db: Session, user_id: int, body: OrderCreate, idempotency_key: str, clients: Clients
) -> tuple[Order, bool]:
    """Create an order and start its payment. Returns (order, created).

    Idempotent: the same key + same body returns the existing order (created=False).
    """
    request_hash = _request_hash(body)
    existing = db.scalar(
        select(Order).where(Order.user_id == user_id, Order.idempotency_key == idempotency_key)
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ValidationFailedError(
                "This Idempotency-Key was already used for a different order.",
                code="IDEMPOTENCY_KEY_REUSED",
            )
        return existing, False

    # Price on the SERVER, from the catalogue. A price sent by the browser could have been
    # edited in the browser's developer tools.
    quote = clients.catalogue.quote(body.product_slug, body.quote)
    _check_eligibility(body, quote)
    buyer = clients.auth.get_user(user_id) or {}

    order = Order(
        user_id=user_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        status=OrderStatus.PENDING_PAYMENT,
        product_slug=quote["product_slug"],
        product_name=quote["product_name"],
        insurer_name=quote["insurer_name"],
        category=quote["category"],
        plan_type=quote["plan_type"],
        quote_request=body.quote,
        price_lines=quote["lines"],
        gst_paise=quote["gst_paise"],
        total_premium_paise=quote["total_premium_paise"],
        proposer=body.proposer.model_dump(mode="json"),
        nominee=body.nominee.model_dump(mode="json") if body.nominee else None,
        vehicle_registration_number=body.vehicle_registration_number,
        buyer_name=buyer.get("full_name") or body.proposer.full_name,
        buyer_email=buyer.get("email"),
    )
    order.history.append(
        OrderEvent(from_status=None, to_status=OrderStatus.PENDING_PAYMENT, note="Order created")
    )
    db.add(order)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent request with the same key inserted first: return that order.
        db.rollback()
        return create(db, user_id, body, idempotency_key, clients)
    order.order_ref = f"ORD-{order.created_at:%Y}-{order.id:06d}"
    db.commit()
    _start_payment(db, order, clients)
    logger.info(
        "order created", extra={"order": order.order_ref, "total": order.total_premium_paise}
    )
    return order, True


def retry_payment(db: Session, user_id: int, public_id: str, clients: Clients) -> Order:
    order = owned(db, user_id, public_id)
    if order.status == OrderStatus.PAYMENT_FAILED:
        _move(order, Trigger.RETRY_PAYMENT, "Customer retried the payment")
    elif not (order.status == OrderStatus.PENDING_PAYMENT and order.payment_intent_id is None):
        raise ConflictError("This order has nothing to pay.", code="NOTHING_TO_PAY")
    _start_payment(db, order, clients)
    return order


def cancel(db: Session, user_id: int, public_id: str, clients: Clients, notify: Notify) -> Order:
    return cancel_order(db, owned(db, user_id, public_id), clients, notify, by="the customer")


def cancel_order(db: Session, order: Order, clients: Clients, notify: Notify, *, by: str) -> Order:
    """Cancel before payment, or refund within free-look. One rule set for customers and admins."""
    if order.status == OrderStatus.ISSUED:
        # Free-look cancellation: refund FIRST, change state only if the money moved.
        until = policy.free_look_until(order.category, order.cover_start)
        if until is None:
            raise ConflictError(
                "Motor policies have no free-look period.", code="FREE_LOOK_NOT_AVAILABLE"
            )
        today = today_ist()
        if today > until:
            raise ConflictError(
                f"The free-look period ended on {until:%d %b %Y}.", code="FREE_LOOK_EXPIRED"
            )
        amount = policy.free_look_refund(order.total_premium_paise, order.cover_start, today)
        clients.payments.refund(
            order.payment_intent_id,
            amount,
            "Free-look cancellation",
            idempotency_key=f"free-look-{order.public_id}",
        )
        _move(
            order,
            Trigger.FREE_LOOK_REFUND,
            f"Free-look cancellation by {by}, refunded {format_inr(amount)}",
        )
        order.refunded_paise = amount
        order.cancelled_at = utcnow()
        db.commit()
        notify(
            "refund_processed",
            dedupe_key=f"refund_processed:{order.public_id}",
            **_recipient(order),
            data={
                "amount_paise": amount,
                "order_ref": order.order_ref,
                "product_name": order.product_name,
            },
        )
        return order

    _move(order, Trigger.CANCEL, f"Cancelled by {by} before payment")
    order.cancelled_at = utcnow()
    db.commit()
    if order.payment_intent_id:
        clients.payments.cancel_intent(order.payment_intent_id)
    notify(
        "order_cancelled",
        dedupe_key=f"order_cancelled:{order.public_id}",
        **_recipient(order),
        data={"order_ref": order.order_ref, "product_name": order.product_name},
    )
    return order


def _recipient(order: Order) -> dict[str, Any]:
    return {"to_email": order.buyer_email, "to_name": order.buyer_name, "user_id": order.user_id}


def _issue(order: Order, notify: Notify) -> None:
    start, end = policy.cover_period(order.category, order.quote_request, today_ist())
    order.cover_start, order.cover_end = start, end
    order.policy_number = policy.policy_number(order.category, start, order.id)
    order.paid_at = utcnow()
    _move(order, Trigger.PAYMENT_SUCCEEDED, f"Paid; policy {order.policy_number} issued")
    notify(
        "policy_issued",
        dedupe_key=f"policy_issued:{order.public_id}",
        **_recipient(order),
        data={
            "policy_number": order.policy_number,
            "product_name": order.product_name,
            "insurer_name": order.insurer_name,
            "start_date": f"{start:%d %b %Y}",
            "end_date": f"{end:%d %b %Y}",
            "amount_paise": order.total_premium_paise,
            "free_look_days": policy.FREE_LOOK_DAYS.get(order.category, 0),
        },
    )


def handle_payment_event(
    db: Session, event: dict[str, Any], clients: Clients, notify: Notify
) -> str:
    """Apply a verified payment webhook. Returns a short outcome string (for logs/tests)."""
    event_id, event_type, data = event["id"], event["type"], event["data"]
    if db.scalar(select(ProcessedEvent.id).where(ProcessedEvent.event_id == event_id)):
        return "duplicate"

    order = db.scalar(select(Order).where(Order.public_id == data["order_ref"]))
    if order is None:
        outcome = "unknown_order"
    elif data["intent_id"] != order.payment_intent_id:
        outcome = "stale_intent"  # e.g. a late event for an earlier, replaced payment attempt
    elif event_type == "payment.succeeded" and order.status == OrderStatus.PENDING_PAYMENT:
        _issue(order, notify)
        outcome = "issued"
    elif event_type == "payment.succeeded" and order.status == OrderStatus.CANCELLED:
        # The customer cancelled while the payment was going through: money arrived for an
        # order that no longer exists. Give it back automatically.
        clients.payments.refund(
            order.payment_intent_id,
            order.total_premium_paise,
            "Order was cancelled before the payment completed",
            idempotency_key=f"auto-refund-{order.public_id}",
        )
        order.refunded_paise = order.total_premium_paise
        order.history.append(
            OrderEvent(
                from_status=order.status,
                to_status=order.status,
                note="Late payment refunded automatically",
            )
        )
        outcome = "refunded_late_payment"
    elif event_type == "payment.failed" and order.status == OrderStatus.PENDING_PAYMENT:
        _move(order, Trigger.PAYMENT_FAILED, f"Payment failed: {data.get('failure_code')}")
        notify(
            "payment_failed",
            dedupe_key=f"payment_failed:{data['intent_id']}",
            **_recipient(order),
            data={
                "amount_paise": order.total_premium_paise,
                "order_ref": order.order_ref,
                "reason": data.get("failure_message") or "The payment was declined",
            },
        )
        outcome = "payment_failed"
    else:
        outcome = "ignored"

    db.add(ProcessedEvent(event_id=event_id, event_type=event_type, outcome=outcome))
    try:
        db.commit()
    except IntegrityError:  # the same event was processed concurrently: that one wins
        db.rollback()
        return "duplicate"
    logger.info("payment event processed", extra={"event": event_id, "outcome": outcome})
    return outcome


# ------------------------------------------------------------------------------ reads
def _next_action(order: Order) -> str:
    status = OrderStatus(order.status)
    if status is OrderStatus.PENDING_PAYMENT:
        return (
            "Complete the payment to activate your policy."
            if order.payment_intent_id
            else "The payment could not be started. Please try again."
        )
    if status is OrderStatus.PAYMENT_FAILED:
        return "The payment failed. Nothing was charged; you can try again."
    if status is OrderStatus.ISSUED:
        until = policy.free_look_until(order.category, order.cover_start)
        if until and today_ist() <= until:
            return (
                f"Your policy is active. You can still cancel for a refund until {until:%d %b %Y}."
            )
        return "Your policy is active."
    if status is OrderStatus.REFUNDED:
        return "Cancelled during the free-look period; the refund has been processed."
    return "This order was cancelled."


def to_out(order: Order) -> OrderOut:
    issued = order.policy_number is not None
    free_look = policy.free_look_until(order.category, order.cover_start) if issued else None
    can_free_look = (
        order.status == OrderStatus.ISSUED and free_look is not None and today_ist() <= free_look
    )
    return OrderOut(
        id=order.public_id,
        order_ref=order.order_ref or "",
        status=order.status,
        status_label=STATUS_LABELS[OrderStatus(order.status)],
        next_action=_next_action(order),
        product=ProductSnapshot(
            slug=order.product_slug,
            name=order.product_name,
            insurer_name=order.insurer_name,
            category=order.category,
            plan_type=order.plan_type,
        ),
        price=PriceOut(
            lines=[PriceLine(**line) for line in order.price_lines],
            gst_paise=order.gst_paise,
            total_paise=order.total_premium_paise,
            total_display=format_inr(order.total_premium_paise),
        ),
        proposer_name=order.proposer["full_name"],
        payment=PaymentInfo(intent_id=order.payment_intent_id, attempts=order.payment_attempts),
        policy=PolicyInfo(
            number=order.policy_number,
            cover_start=order.cover_start,
            cover_end=order.cover_end,
            free_look_until=free_look,
        )
        if issued
        else None,
        refunded_paise=order.refunded_paise,
        can_cancel=can(order.status, Trigger.CANCEL) or can_free_look,
        can_retry_payment=can(order.status, Trigger.RETRY_PAYMENT)
        or (order.status == OrderStatus.PENDING_PAYMENT and order.payment_intent_id is None),
        history=[
            HistoryItem(status=h.to_status, note=h.note, at=h.created_at) for h in order.history
        ],
        created_at=order.created_at,
    )


_SUM_INSURED_KEYS = ("sum_insured_paise", "idv_paise", "cover_paise")


def policy_snapshot(db: Session, public_id: str) -> PolicySnapshot:
    """Facts another service needs to check a claim (owner, status, cover, amounts)."""
    order = db.scalar(select(Order).where(Order.public_id == public_id))
    if order is None:
        raise NotFoundError("Order not found.", code="ORDER_NOT_FOUND")
    quote = order.quote_request or {}
    sum_insured = next((int(quote[k]) for k in _SUM_INSURED_KEYS if quote.get(k)), None)
    dob = order.proposer.get("date_of_birth")
    return PolicySnapshot(
        order_id=order.public_id,
        user_id=order.user_id,
        status=order.status,
        category=order.category,
        plan_type=order.plan_type,
        product_slug=order.product_slug,
        product_name=order.product_name,
        insurer_name=order.insurer_name,
        policy_number=order.policy_number,
        cover_start=order.cover_start,
        cover_end=order.cover_end,
        sum_insured_paise=sum_insured,
        vehicle_registration_number=order.vehicle_registration_number,
        proposer_name=order.proposer.get("full_name", ""),
        proposer_date_of_birth=date.fromisoformat(dob) if dob else None,
        buyer_name=order.buyer_name,
        buyer_email=order.buyer_email,
        total_premium_paise=order.total_premium_paise,
    )


def get(db: Session, user_id: int, public_id: str) -> OrderOut:
    return to_out(owned(db, user_id, public_id))


def list_for_user(db: Session, user_id: int, page: PageParams) -> Page[OrderListItem]:
    base = select(Order).where(Order.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Order.created_at.desc(), Order.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        OrderListItem(
            id=o.public_id,
            order_ref=o.order_ref or "",
            status=o.status,
            status_label=STATUS_LABELS[OrderStatus(o.status)],
            product_name=o.product_name,
            total_display=format_inr(o.total_premium_paise),
            policy_number=o.policy_number,
            created_at=o.created_at,
        )
        for o in rows
    ]
    return Page[OrderListItem](items=items, total=total, page=page.page, page_size=page.page_size)
