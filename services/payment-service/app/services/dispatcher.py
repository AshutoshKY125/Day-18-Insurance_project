"""Delivering outbox events as signed webhooks, with retries and exponential backoff.

Delivery is **at-least-once**: if the receiver processed an event but its "200 OK" got
lost, we retry and it receives the event again. The receiver must therefore de-duplicate
by event id (order-service does). Exactly-once delivery over a network is not possible;
at-least-once delivery plus idempotent processing gives the same effect.
"""

import json
import logging
from datetime import timedelta

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import OutboxEvent
from insurewise_common.clock import utcnow
from insurewise_common.webhooks import SIGNATURE_HEADER, sign

logger = logging.getLogger(__name__)

MAX_BACKOFF_SECONDS = 300
# Longer than one delivery can take (5 s read timeout + connect retries), so a lease never
# expires while its owner is still working.
LEASE_SECONDS = 30


def backoff_seconds(attempts: int) -> int:
    """2, 4, 8, 16 ... seconds, capped at 5 minutes.

    Exponential backoff gives a struggling receiver room to recover instead of hammering
    it at a fixed rate.
    """
    return min(2**attempts, MAX_BACKOFF_SECONDS)


def claim(db: Session, event: OutboxEvent, lease_seconds: int = LEASE_SECONDS) -> bool:
    """Atomically take ownership of a pending event, or report that someone else has it.

    One UPDATE with the condition in its WHERE clause: the database applies it to the row
    only if nobody holds a valid lease. Exactly one concurrent caller sees rowcount == 1.
    (PostgreSQL also offers SELECT ... FOR UPDATE SKIP LOCKED for whole queues of jobs.)
    A lease that expires (e.g. the process crashed mid-delivery) can be claimed again.
    """
    now = utcnow()
    result = db.execute(
        update(OutboxEvent)
        .where(
            OutboxEvent.id == event.id,
            OutboxEvent.status == "pending",
            or_(OutboxEvent.locked_until.is_(None), OutboxEvent.locked_until < now),
        )
        .values(locked_until=now + timedelta(seconds=lease_seconds))
    )
    db.commit()
    if result.rowcount != 1:
        return False
    db.refresh(event)  # re-read: another worker may have updated attempts meanwhile
    return True


def deliver(db: Session, http: httpx.Client, event: OutboxEvent, settings: Settings) -> bool:
    """Try to deliver one event now. Updates its row; returns True on success."""
    if not claim(db, event):
        logger.info("event already being delivered elsewhere", extra={"event": event.event_id})
        return False
    # Serialise ONCE and sign exactly these bytes: the receiver verifies the raw body.
    body = json.dumps(event.payload, separators=(",", ":"), sort_keys=True).encode()
    signature = sign(body, settings.payment_webhook_secret.get_secret_value())
    event.attempts += 1
    try:
        response = http.post(
            settings.webhook_path,
            content=body,
            headers={"Content-Type": "application/json", SIGNATURE_HEADER: signature},
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        event.locked_until = None  # release the lease
        event.last_error = f"{type(exc).__name__}: {exc}"[:300]
        if event.attempts >= settings.max_webhook_attempts:
            event.status = "dead"  # needs a human: alert in a real system
            logger.error(
                "webhook gave up", extra={"event": event.event_id, "attempts": event.attempts}
            )
        else:
            event.next_attempt_at = utcnow() + timedelta(seconds=backoff_seconds(event.attempts))
            logger.warning(
                "webhook failed; will retry",
                extra={"event": event.event_id, "attempts": event.attempts},
            )
        db.commit()
        return False

    event.status = "delivered"
    event.locked_until = None
    event.delivered_at = utcnow()
    db.commit()
    logger.info("webhook delivered", extra={"event": event.event_id, "type": event.event_type})
    return True


def dispatch_pending(db: Session, http: httpx.Client, settings: Settings, limit: int = 50) -> int:
    """Deliver every pending event whose retry time has come. Returns how many succeeded."""
    due = db.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.status == "pending", OutboxEvent.next_attempt_at <= utcnow())
        .order_by(OutboxEvent.id)  # oldest first, so events arrive in the order they happened
        .limit(limit)
    ).all()
    return sum(deliver(db, http, event, settings) for event in due)
