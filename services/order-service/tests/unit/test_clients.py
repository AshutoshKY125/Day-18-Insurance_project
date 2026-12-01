"""The HTTP clients' error mapping, against faked services (respx).

Each client turns another service's HTTP answer into OUR domain error. These mappings
are business decisions (what is fatal, what we can live without), so they are tested.
"""

import httpx
import pytest
import respx

from app.clients.services import AuthClient, CatalogueClient, PaymentClient
from insurewise_common.errors import (
    DependencyUnavailableError,
    NotFoundError,
    ValidationFailedError,
)

BASE = "http://svc.test"
QUOTE = "/api/v1/catalogue/products/p/quote"


def _http() -> httpx.Client:
    return httpx.Client(base_url=BASE)


@respx.mock(base_url=BASE)
def test_catalogue_quote_ok(respx_mock):
    respx_mock.post(QUOTE).mock(return_value=httpx.Response(200, json={"total_premium_paise": 5}))
    assert CatalogueClient(_http()).quote("p", {})["total_premium_paise"] == 5


@respx.mock(base_url=BASE)
def test_catalogue_422_keeps_its_code(respx_mock):
    envelope = {
        "error": {"code": "AGE_NOT_ELIGIBLE", "message": "Too old", "details": {"max_age": 65}}
    }
    respx_mock.post(QUOTE).mock(return_value=httpx.Response(422, json=envelope))
    with pytest.raises(ValidationFailedError) as info:
        CatalogueClient(_http()).quote("p", {})
    assert (info.value.code, info.value.details) == ("AGE_NOT_ELIGIBLE", {"max_age": 65})


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(404), NotFoundError),
        (httpx.Response(500), DependencyUnavailableError),
        (httpx.ConnectError("down"), DependencyUnavailableError),
    ],
)
def test_catalogue_failures(response, error):
    with respx.mock(base_url=BASE) as mock:
        route = mock.post(QUOTE)
        if isinstance(response, Exception):
            route.mock(side_effect=response)
        else:
            route.mock(return_value=response)
        with pytest.raises(error):
            CatalogueClient(_http()).quote("p", {})


@respx.mock(base_url=BASE)
def test_auth_down_is_tolerated(respx_mock):
    respx_mock.get("/api/v1/internal/users/7").mock(side_effect=httpx.ConnectError("down"))
    assert AuthClient(_http()).get_user(7) is None


@respx.mock(base_url=BASE)
def test_auth_ok(respx_mock):
    respx_mock.get("/api/v1/internal/users/7").mock(
        return_value=httpx.Response(200, json={"email": "a@b.in"})
    )
    assert AuthClient(_http()).get_user(7)["email"] == "a@b.in"


@respx.mock(base_url=BASE)
def test_payment_intent_sends_idempotency_key(respx_mock):
    route = respx_mock.post("/api/v1/internal/payments/intents").mock(
        return_value=httpx.Response(201, json={"id": "pi_1"})
    )
    assert PaymentClient(_http()).create_intent({"a": 1}, "key-123")["id"] == "pi_1"
    assert route.calls.last.request.headers["Idempotency-Key"] == "key-123"


@respx.mock(base_url=BASE)
def test_payment_intent_failure_returns_none(respx_mock):
    respx_mock.post("/api/v1/internal/payments/intents").mock(return_value=httpx.Response(503))
    assert PaymentClient(_http()).create_intent({}, "k") is None


@respx.mock(base_url=BASE)
def test_cancel_intent_is_best_effort(respx_mock):
    respx_mock.post("/api/v1/internal/payments/intents/pi_1/cancel").mock(
        side_effect=httpx.ConnectError("x")
    )
    PaymentClient(_http()).cancel_intent("pi_1")  # no exception


@respx.mock(base_url=BASE)
def test_refund(respx_mock):
    url = "/api/v1/internal/payments/intents/pi_1/refunds"
    route = respx_mock.post(url).mock(return_value=httpx.Response(201, json={"id": "re_1"}))
    assert PaymentClient(_http()).refund("pi_1", 100, "why", "rk")["id"] == "re_1"
    assert route.calls.last.request.headers["Idempotency-Key"] == "rk"
    route.mock(return_value=httpx.Response(500))
    with pytest.raises(DependencyUnavailableError):
        PaymentClient(_http()).refund("pi_1", 100, "why", "rk")
