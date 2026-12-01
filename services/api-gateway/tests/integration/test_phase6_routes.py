"""Phase 6 routes: orders, payments, notifications (all login required)."""

import httpx
import pytest

from app.routing import AuthMode, match_route
from tests.conftest import make_token


@pytest.mark.parametrize(
    ("path", "upstream"),
    [
        ("/api/v1/orders", "orders"),
        ("/api/v1/orders/abc/cancel", "orders"),
        ("/api/v1/payments/intents/pi_1/confirm", "payments"),
        ("/api/v1/notifications", "notifications"),
    ],
)
def test_buying_routes_need_login(path, upstream):
    rule = match_route(path)
    assert (rule.upstream, rule.auth) == (upstream, AuthMode.REQUIRED)


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/internal/payment-events",  # the webhook must never be reachable from outside
        "/api/v1/internal/payments/intents",
        "/api/v1/internal/notifications",
    ],
)
def test_internal_endpoints_are_not_exposed(client, path):
    assert client.post(path, json={}).status_code == 404


def test_idempotency_key_reaches_order_service(client, upstreams):
    route = upstreams.post("http://orders.test/api/v1/orders").mock(
        return_value=httpx.Response(201, json={})
    )
    client.post(
        "/api/v1/orders",
        json={},
        headers={"Authorization": f"Bearer {make_token('7')}", "Idempotency-Key": "abc-12345"},
    )
    sent = route.calls.last.request.headers
    assert sent["Idempotency-Key"] == "abc-12345"
    assert sent["X-User-Id"] == "7"


def test_payments_have_their_own_bucket(client):
    assert match_route("/api/v1/payments/intents/x/confirm").rate_limit == "payment"
    assert "payment" in client.app.state.limiters  # every named bucket must exist
