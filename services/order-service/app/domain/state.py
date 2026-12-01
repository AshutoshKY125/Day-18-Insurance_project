"""The order lifecycle as an explicit state machine.

Every allowed move is ONE row in ``TRANSITIONS``. Anything not listed is impossible by
construction: you cannot refund an unpaid order or issue a cancelled one, however the
calls arrive. Scattered ``if status == ...`` checks across the code would eventually
disagree; a single table cannot.

    pending_payment --payment_succeeded--> issued --free_look_refund--> refunded
          |   ^
          |   '--retry_payment-- payment_failed
          |--payment_failed-------------^   |
          '--cancel--> cancelled <--cancel--'
"""

from enum import StrEnum

from insurewise_common.errors import ConflictError


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    PAYMENT_FAILED = "payment_failed"
    ISSUED = "issued"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class Trigger(StrEnum):
    PAYMENT_SUCCEEDED = "payment_succeeded"
    PAYMENT_FAILED = "payment_failed"
    RETRY_PAYMENT = "retry_payment"
    CANCEL = "cancel"
    FREE_LOOK_REFUND = "free_look_refund"


TRANSITIONS: dict[tuple[OrderStatus, Trigger], OrderStatus] = {
    (OrderStatus.PENDING_PAYMENT, Trigger.PAYMENT_SUCCEEDED): OrderStatus.ISSUED,
    (OrderStatus.PENDING_PAYMENT, Trigger.PAYMENT_FAILED): OrderStatus.PAYMENT_FAILED,
    (OrderStatus.PENDING_PAYMENT, Trigger.CANCEL): OrderStatus.CANCELLED,
    (OrderStatus.PAYMENT_FAILED, Trigger.RETRY_PAYMENT): OrderStatus.PENDING_PAYMENT,
    (OrderStatus.PAYMENT_FAILED, Trigger.CANCEL): OrderStatus.CANCELLED,
    (OrderStatus.ISSUED, Trigger.FREE_LOOK_REFUND): OrderStatus.REFUNDED,
}

STATUS_LABELS = {
    OrderStatus.PENDING_PAYMENT: "Waiting for payment",
    OrderStatus.PAYMENT_FAILED: "Payment failed",
    OrderStatus.ISSUED: "Policy active",
    OrderStatus.CANCELLED: "Cancelled",
    OrderStatus.REFUNDED: "Cancelled and refunded",
}


def can(current: OrderStatus | str, trigger: Trigger) -> bool:
    return (OrderStatus(current), trigger) in TRANSITIONS


def next_status(current: OrderStatus | str, trigger: Trigger) -> OrderStatus:
    """The status after ``trigger``, or 409 if this move is not allowed."""
    try:
        return TRANSITIONS[(OrderStatus(current), trigger)]
    except KeyError:
        raise ConflictError(
            f"An order that is '{current}' cannot do '{trigger}'.",
            code="INVALID_ORDER_STATE",
            details={"status": str(current), "action": str(trigger)},
        ) from None
