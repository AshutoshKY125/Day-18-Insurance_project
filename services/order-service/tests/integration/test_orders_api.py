from datetime import timedelta

import pytest
from sqlalchemy.orm.exc import StaleDataError

from app.database import SessionLocal
from app.models import Order
from insurewise_common.clock import today_ist
from insurewise_common.errors import DependencyUnavailableError, ValidationFailedError
from tests.conftest import TOTAL, USER, create, health_order, send_event, term_order


def _get(client, order_id, headers=USER):
    return client.get(f"/api/v1/orders/{order_id}", headers=headers)


# ------------------------------------------------------------------------------ create
def test_create_prices_on_the_server_and_starts_payment(client, fakes):
    response = create(client)
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "pending_payment"
    assert order["order_ref"].startswith("ORD-")
    assert order["price"]["total_paise"] == TOTAL
    assert order["payment"]["intent_id"].startswith("pi_")
    assert order["next_action"] == "Complete the payment to activate your policy."
    intent = fakes.payments.intents[0]
    assert (intent["amount_paise"], intent["receipt_email"]) == (TOTAL, "asha@example.in")
    assert intent["key"] == f"{order['id']}-attempt-1"


def test_client_cannot_send_a_price(client):
    body = health_order() | {"total_premium_paise": 1}
    assert create(client, body).status_code == 422  # extra="forbid"


def test_same_key_same_body_returns_the_same_order(client, fakes):
    first, second = create(client), create(client)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(fakes.payments.intents) == 1  # no second payment started


def test_same_key_different_body_is_rejected(client):
    create(client)
    other = health_order(product_slug="suraksha-family-shield")
    assert create(client, other).json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_idempotency_key_required(client):
    assert client.post("/api/v1/orders", json=health_order(), headers=USER).status_code == 422


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (term_order(age=25), "AGE_MISMATCH"),
        (term_order(nominee=None), "NOMINEE_REQUIRED"),
        (
            health_order(
                quote={"category": "health", "eldest_member_age": 20, "sum_insured_paise": 1}
            ),
            "AGE_MISMATCH",
        ),
        (health_order(quote={"category": "motor_car", "idv_paise": 1}), "VEHICLE_NUMBER_REQUIRED"),
    ],
)
def test_eligibility_rules(client, body, code):
    response = create(client, body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


def test_catalogue_errors_pass_through(client, fakes):
    fakes.catalogue.fail = ValidationFailedError("Too old", code="AGE_NOT_ELIGIBLE")
    assert create(client).json()["error"]["code"] == "AGE_NOT_ELIGIBLE"
    fakes.catalogue.fail = DependencyUnavailableError(code="CATALOGUE_UNAVAILABLE")
    assert create(client, key="order-key-0002").status_code == 503


def test_payment_service_down_keeps_the_order_for_retry(client, fakes):
    fakes.payments.down = True
    order = create(client).json()
    assert order["payment"]["intent_id"] is None
    assert order["can_retry_payment"] is True
    fakes.payments.down = False
    retried = client.post(f"/api/v1/orders/{order['id']}/payment", headers=USER).json()
    assert retried["payment"]["intent_id"].startswith("pi_")
    assert retried["payment"]["attempts"] == 2


# ----------------------------------------------------------------------------- webhook
def test_payment_success_issues_the_policy(client, fakes):
    order = create(client).json()
    response = send_event(client, order)
    assert response.json()["outcome"] == "issued"

    issued = _get(client, order["id"]).json()
    assert issued["status"] == "issued"
    assert issued["policy"]["number"].startswith("IW/HLT/")
    assert issued["policy"]["cover_start"] == today_ist().isoformat()
    assert issued["policy"]["free_look_until"] == (today_ist() + timedelta(days=30)).isoformat()
    assert [h["status"] for h in issued["history"]] == ["pending_payment", "issued"]
    template, kwargs = fakes.notifier.sent[-1]
    assert template == "policy_issued"
    assert kwargs["data"]["policy_number"] == issued["policy"]["number"]


def test_duplicate_event_is_processed_once(client, fakes):
    order = create(client).json()
    send_event(client, order, event_id="evt_same")
    again = send_event(client, order, event_id="evt_same")
    assert again.json()["outcome"] == "duplicate"
    assert [t for t, _ in fakes.notifier.sent].count("policy_issued") == 1


def test_forged_or_unsigned_events_are_rejected(client):
    order = create(client).json()
    forged = send_event(client, order, secret="attacker-secret-" + "z" * 32)
    assert forged.status_code == 401
    assert _get(client, order["id"]).json()["status"] == "pending_payment"


def test_failed_payment_then_retry_then_stale_event(client, fakes):
    order = create(client).json()
    first_intent = order["payment"]["intent_id"]
    send_event(
        client, order, "payment.failed", failure_code="card_declined", failure_message="Declined"
    )
    failed = _get(client, order["id"]).json()
    assert failed["status"] == "payment_failed"
    assert fakes.notifier.sent[-1][0] == "payment_failed"

    retried = client.post(f"/api/v1/orders/{order['id']}/payment", headers=USER).json()
    assert retried["status"] == "pending_payment"
    assert retried["payment"]["intent_id"] != first_intent

    # A late event about the OLD intent must not touch the new attempt.
    stale = send_event(client, order, intent_id=first_intent)
    assert stale.json()["outcome"] == "stale_intent"
    assert _get(client, order["id"]).json()["status"] == "pending_payment"


# ------------------------------------------------------------------------------ cancel
def test_cancel_before_payment(client, fakes):
    order = create(client).json()
    cancelled = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER).json()
    assert cancelled["status"] == "cancelled"
    assert fakes.payments.cancelled == [order["payment"]["intent_id"]]
    assert fakes.notifier.sent[-1][0] == "order_cancelled"
    again = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER)
    assert again.json()["error"]["code"] == "INVALID_ORDER_STATE"


def test_payment_arriving_after_cancel_is_refunded_automatically(client, fakes):
    order = create(client).json()
    client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER)
    outcome = send_event(client, order).json()["outcome"]
    assert outcome == "refunded_late_payment"
    assert fakes.payments.refunds[0]["amount"] == TOTAL
    final = _get(client, order["id"]).json()
    assert (final["status"], final["refunded_paise"]) == ("cancelled", TOTAL)


def test_free_look_cancellation_refunds(client, fakes):
    order = create(client).json()
    send_event(client, order)
    refunded = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER).json()
    assert refunded["status"] == "refunded"
    assert refunded["refunded_paise"] == TOTAL  # cancelled on day 0: full refund
    assert fakes.payments.refunds[0]["key"] == f"free-look-{order['id']}"
    assert fakes.notifier.sent[-1][0] == "refund_processed"


def test_free_look_refund_failure_changes_nothing(client, fakes):
    order = create(client).json()
    send_event(client, order)
    fakes.payments.refund_down = True
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER)
    assert response.status_code == 503
    assert _get(client, order["id"]).json()["status"] == "issued"


def test_free_look_expired(client, monkeypatch):
    order = create(client).json()
    send_event(client, order)
    from app.services import orders as service_module

    monkeypatch.setattr(service_module, "today_ist", lambda: today_ist() + timedelta(days=31))
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER)
    assert response.json()["error"]["code"] == "FREE_LOOK_EXPIRED"


def test_motor_has_no_free_look(client):
    body = health_order(
        quote={"category": "motor_car", "idv_paise": 1},
        vehicle_registration_number="MH12AB1234",
    )
    order = create(client, body).json()
    send_event(client, order)
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER)
    assert response.json()["error"]["code"] == "FREE_LOOK_NOT_AVAILABLE"


# --------------------------------------------------------------------- privacy & locking
def test_orders_are_private(client):
    order = create(client).json()
    assert _get(client, order["id"], headers={"X-User-Id": "8"}).status_code == 404
    assert client.get("/api/v1/orders", headers={"X-User-Id": "8"}).json()["total"] == 0
    listing = client.get("/api/v1/orders", headers=USER).json()
    assert listing["items"][0]["order_ref"] == order["order_ref"]


def test_optimistic_locking_detects_concurrent_updates(client):
    order_id = create(client).json()["id"]
    with SessionLocal() as first, SessionLocal() as second:
        a = first.query(Order).filter_by(public_id=order_id).one()
        b = second.query(Order).filter_by(public_id=order_id).one()
        a.status = "cancelled"
        first.commit()  # version 1 -> 2
        b.status = "issued"  # b still believes the row is at version 1
        with pytest.raises(StaleDataError):
            second.commit()


def test_api_requires_key_and_login(client):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/orders", headers=USER).status_code == 401
    assert client.get("/api/v1/orders").status_code == 401
