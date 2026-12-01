import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.main import app
from app.models import OutboxEvent
from app.services.dispatcher import backoff_seconds, dispatch_pending
from insurewise_common.clock import utcnow
from insurewise_common.webhooks import verify
from tests.conftest import WEBHOOK, WEBHOOK_SECRET, intent_body

INTENTS = "/api/v1/internal/payments/intents"
USER = {"X-User-Id": "7"}


def _create(client, key="idem-key-0001", **overrides):
    return client.post(INTENTS, json=intent_body(**overrides), headers={"Idempotency-Key": key})


def _confirm(client, intent_id, method="upi_test_success", headers=USER):
    return client.post(
        f"/api/v1/payments/intents/{intent_id}/confirm",
        json={"payment_method": method},
        headers=headers,
    )


# ------------------------------------------------------------------------------ create
def test_create_is_idempotent(client):
    first = _create(client)
    again = _create(client)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert first.json()["id"].startswith("pi_")
    assert first.json()["status"] == "requires_payment"


def test_reusing_a_key_for_different_data_is_rejected(client):
    _create(client)
    response = _create(client, amount_paise=1)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_idempotency_key_is_required(client):
    assert client.post(INTENTS, json=intent_body()).status_code == 422


# ----------------------------------------------------------------------------- confirm
def test_successful_payment_sends_signed_webhook_and_receipt(client, orders, fake_notifier):
    route = orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    intent = _create(client).json()
    paid = _confirm(client, intent["id"])
    assert paid.status_code == 200
    assert paid.json()["status"] == "succeeded"

    request = route.calls.last.request
    verify(request.content, request.headers["X-Signature"], WEBHOOK_SECRET)  # raises if invalid
    event = json.loads(request.content)
    assert event["type"] == "payment.succeeded"
    assert event["id"].startswith("evt_")
    assert event["data"]["order_ref"] == "order-1"

    assert fake_notifier.sent[0][0] == "payment_receipt"
    assert fake_notifier.sent[0][1]["data"]["method"] == "UPI (test)"


def test_declined_payment_sends_failed_event_and_no_receipt(client, orders, fake_notifier):
    route = orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    intent = _create(client).json()
    failed = _confirm(client, intent["id"], "card_test_declined").json()
    assert failed["status"] == "failed"
    assert failed["failure_code"] == "card_declined"
    assert json.loads(route.calls.last.request.content)["type"] == "payment.failed"
    assert fake_notifier.sent == []
    # A failed intent can't be paid again: the order must create a new one.
    assert _confirm(client, intent["id"]).json()["error"]["code"] == "PAYMENT_NOT_PAYABLE"


def test_double_click_charges_once(client, orders):
    route = orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    intent = _create(client).json()
    _confirm(client, intent["id"])
    second = _confirm(client, intent["id"])
    assert second.json()["status"] == "succeeded"
    assert route.call_count == 1  # one event, one webhook


def test_only_the_owner_can_pay(client, orders):
    intent = _create(client).json()
    response = _confirm(client, intent["id"], headers={"X-User-Id": "8"})
    assert response.status_code == 404


def test_real_card_numbers_are_not_accepted(client):
    intent = _create(client).json()
    response = client.post(
        f"/api/v1/payments/intents/{intent['id']}/confirm",
        json={"payment_method": "4111111111111111"},
        headers=USER,
    )
    assert response.status_code == 422


def test_cancelled_intent_cannot_be_paid(client):
    intent = _create(client).json()
    assert client.post(f"{INTENTS}/{intent['id']}/cancel").json()["status"] == "canceled"
    assert _confirm(client, intent["id"]).status_code == 409


# ------------------------------------------------------------------- outbox & dispatch
def test_failed_webhook_stays_in_outbox_and_is_retried(client, orders, db):
    orders.post(WEBHOOK).mock(side_effect=httpx.ConnectError("order-service down"))
    intent = _create(client).json()
    assert _confirm(client, intent["id"]).json()["status"] == "succeeded"  # payment still OK

    event = db.scalar(select(OutboxEvent))
    assert (event.status, event.attempts) == ("pending", 1)
    assert event.next_attempt_at > utcnow()  # backoff scheduled

    # order-service comes back; make the retry due and run the dispatcher.
    orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    event.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert dispatch_pending(db, client.app.state.webhook_http, get_settings()) == 1
    db.refresh(event)
    assert (event.status, event.attempts) == ("delivered", 2)


def test_gives_up_after_max_attempts(client, orders, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_webhook_attempts", 2)
    orders.post(WEBHOOK).mock(return_value=httpx.Response(500))
    intent = _create(client).json()
    _confirm(client, intent["id"])
    event = db.scalar(select(OutboxEvent))
    event.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.commit()
    dispatch_pending(db, client.app.state.webhook_http, get_settings())
    db.refresh(event)
    assert event.status == "dead"


def test_only_one_worker_can_claim_an_event(client, orders, db):
    """Regression test for the race found live: request thread vs background dispatcher."""
    from app.database import SessionLocal
    from app.services.dispatcher import claim

    orders.post(WEBHOOK).mock(side_effect=httpx.ConnectError("down"))
    intent = _create(client).json()
    _confirm(client, intent["id"])
    event = db.scalar(select(OutboxEvent))
    event.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.commit()

    with SessionLocal() as worker_a, SessionLocal() as worker_b:
        a = worker_a.get(OutboxEvent, event.id)
        b = worker_b.get(OutboxEvent, event.id)
        assert claim(worker_a, a) is True
        assert claim(worker_b, b) is False  # held by worker A: B must not deliver it

    # An expired lease (owner crashed) can be taken over.
    event.locked_until = utcnow() - timedelta(seconds=1)
    db.commit()
    assert claim(db, event) is True


def test_attempts_are_counted_exactly(client, orders, db):
    orders.post(WEBHOOK).mock(side_effect=httpx.ConnectError("down"))
    intent = _create(client).json()
    _confirm(client, intent["id"])  # immediate attempt: 1
    event = db.scalar(select(OutboxEvent))
    orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    event.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.commit()
    dispatch_pending(db, client.app.state.webhook_http, get_settings())  # attempt 2: delivered
    db.refresh(event)
    assert (event.status, event.attempts, event.locked_until) == ("delivered", 2, None)


@pytest.mark.parametrize(("attempts", "seconds"), [(1, 2), (3, 8), (8, 256), (9, 300), (20, 300)])
def test_backoff(attempts, seconds):
    assert backoff_seconds(attempts) == seconds


# ------------------------------------------------------------------------------ refund
def test_refunds(client, orders):
    orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    intent = _create(client).json()
    _confirm(client, intent["id"])
    url = f"{INTENTS}/{intent['id']}/refunds"

    partial = client.post(
        url,
        json={"amount_paise": 1000, "reason": "test"},
        headers={"Idempotency-Key": "refund-key-1"},
    )
    assert partial.status_code == 201
    replay = client.post(
        url,
        json={"amount_paise": 1000, "reason": "test"},
        headers={"Idempotency-Key": "refund-key-1"},
    )
    assert replay.json()["id"] == partial.json()["id"]  # refunded once

    status_now = client.get(f"{INTENTS}/{intent['id']}").json()
    assert (status_now["status"], status_now["refunded_paise"]) == ("partially_refunded", 1000)

    too_much = client.post(
        url,
        json={"amount_paise": 10**9, "reason": "x"},
        headers={"Idempotency-Key": "refund-key-2"},
    )
    assert too_much.json()["error"]["code"] == "REFUND_TOO_LARGE"


def test_unpaid_intent_cannot_be_refunded(client):
    intent = _create(client).json()
    response = client.post(
        f"{INTENTS}/{intent['id']}/refunds",
        json={"amount_paise": 1, "reason": "x"},
        headers={"Idempotency-Key": "refund-key-3"},
    )
    assert response.json()["error"]["code"] == "NOT_REFUNDABLE"


# ------------------------------------------------------------------------------- misc
def test_methods_and_access_control(client):
    methods = client.get("/api/v1/payments/methods", headers=USER).json()
    assert {m["id"] for m in methods} >= {"upi_test_success", "card_test_declined"}
    assert client.get("/api/v1/payments/methods").status_code == 401  # login required
    from fastapi.testclient import TestClient

    with TestClient(app) as anonymous:
        assert anonymous.post(INTENTS, json=intent_body()).status_code == 401
