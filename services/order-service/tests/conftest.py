"""Order-service test fixtures: fakes for catalogue, auth, payments and notifications."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["PAYMENT_WEBHOOK_SECRET"] = "test-webhook-secret-" + "w" * 32
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AZURE_STORAGE_CONNECTION_STRING"] = ""  # tests use an in-memory store

import json
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api.deps import clients, notifier
from app.clients.services import Clients
from app.database import Base, SessionLocal, engine
from app.main import app
from insurewise_common.clock import today_ist
from insurewise_common.errors import (
    DependencyUnavailableError,
    NotFoundError,
    ValidationFailedError,
)
from insurewise_common.webhooks import sign

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
WEBHOOK_SECRET = os.environ["PAYMENT_WEBHOOK_SECRET"]
USER = {"X-User-Id": "7"}
TOTAL = 2_327_602


class FakeCatalogue:
    def __init__(self) -> None:
        self.fail: Exception | None = None

    def quote(self, slug, body):
        if self.fail:
            raise self.fail
        category = body["category"]
        return {
            "product_slug": slug,
            "product_name": "Family Shield",
            "insurer_name": "Prithvi General Insurance",
            "category": category,
            "plan_type": "family_floater" if category == "health" else "level_term",
            "lines": [{"label": "Base premium", "amount_paise": TOTAL, "amount_display": "x"}],
            "gst_paise": 0,
            "total_premium_paise": TOTAL,
        }


class FakeAuth:
    def get_user(self, user_id):
        return {"id": user_id, "full_name": "Asha Rao", "email": "asha@example.in"}


class FakePayments:
    def __init__(self) -> None:
        self.down = False
        self.refund_down = False
        self.intents: list[dict] = []
        self.cancelled: list[str] = []
        self.refunds: list[dict] = []

    def create_intent(self, body, idempotency_key):
        if self.down:
            return None
        intent = {"id": f"pi_{uuid.uuid4().hex[:8]}", "key": idempotency_key, **body}
        self.intents.append(intent)
        return intent

    def cancel_intent(self, intent_id):
        self.cancelled.append(intent_id)

    def refund(self, intent_id, amount_paise, reason, idempotency_key):
        if self.refund_down:
            raise DependencyUnavailableError(code="REFUND_UNAVAILABLE")
        self.refunds.append({"intent": intent_id, "amount": amount_paise, "key": idempotency_key})
        return {"id": "re_1"}


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def send(self, template, **kwargs):
        self.sent.append((template, kwargs))
        return True


@pytest.fixture(autouse=True)
def _fresh():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.dependency_overrides.clear()


@pytest.fixture
def fakes():
    services = Clients(catalogue=FakeCatalogue(), auth=FakeAuth(), payments=FakePayments())
    sent = FakeNotifier()
    app.dependency_overrides[clients] = lambda: services
    app.dependency_overrides[notifier] = lambda: sent
    services.notifier = sent  # handy access in tests
    return services


@pytest.fixture
def client(fakes):
    with TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY}) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def dob_for_age(age: int) -> str:
    """A date of birth giving exactly ``age`` today: 1 January has always passed by today."""
    return date(today_ist().year - age, 1, 1).isoformat()


def health_order(**overrides) -> dict:
    return {
        "product_slug": "prithvi-family-shield",
        "quote": {
            "category": "health",
            "eldest_member_age": 34,
            "adults": 2,
            "children": 1,
            "sum_insured_paise": 200_000_000,
        },
        "proposer": {
            "full_name": "Asha Rao",
            "date_of_birth": dob_for_age(34),
            "phone": "9876543210",
        },
    } | overrides


def term_order(age: int = 30, **overrides) -> dict:
    return {
        "product_slug": "abhay-life-smart-term",
        "quote": {
            "category": "term_life",
            "age": age,
            "cover_paise": 1_000_000_000,
            "term_years": 30,
        },
        "proposer": {
            "full_name": "Asha Rao",
            "date_of_birth": dob_for_age(30),
            "phone": "9876543210",
        },
        "nominee": {"full_name": "Ravi Rao", "relationship": "spouse"},
    } | overrides


def create(client, body=None, key="order-key-0001", headers=USER):
    return client.post(
        "/api/v1/orders", json=body or health_order(), headers=headers | {"Idempotency-Key": key}
    )


def send_event(
    client,
    order: dict,
    event_type="payment.succeeded",
    event_id=None,
    intent_id=None,
    secret=WEBHOOK_SECRET,
    **data,
):
    event = {
        "id": event_id or f"evt_{uuid.uuid4().hex[:8]}",
        "type": event_type,
        "data": {
            "intent_id": intent_id or order["payment"]["intent_id"],
            "order_ref": order["id"],
            "amount_paise": TOTAL,
            "failure_code": data.get("failure_code"),
            "failure_message": data.get("failure_message"),
        },
    }
    body = json.dumps(event).encode()
    return client.post(
        "/api/v1/internal/payment-events",
        content=body,
        headers={"X-Signature": sign(body, secret), "Content-Type": "application/json"},
    )


__all__ = [
    "INTERNAL_KEY",
    "USER",
    "NotFoundError",
    "ValidationFailedError",
    "create",
    "health_order",
    "send_event",
    "term_order",
]
