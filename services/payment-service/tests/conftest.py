import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["PAYMENT_WEBHOOK_SECRET"] = "test-webhook-secret-" + "w" * 32
os.environ["ORDER_SERVICE_URL"] = "http://orders.test"
os.environ["DISPATCHER_INTERVAL_SECONDS"] = "3600"  # tests trigger dispatching explicitly
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
import respx
from fastapi.testclient import TestClient

from app.api.deps import notifier
from app.database import Base, SessionLocal, engine
from app.main import app

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
WEBHOOK_SECRET = os.environ["PAYMENT_WEBHOOK_SECRET"]
ORDERS = "http://orders.test"
WEBHOOK = "/api/v1/internal/payment-events"


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def send(self, template: str, **kwargs) -> bool:
        self.sent.append((template, kwargs))
        return True


@pytest.fixture(autouse=True)
def _fresh():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.dependency_overrides.clear()


@pytest.fixture
def fake_notifier() -> FakeNotifier:
    fake = FakeNotifier()
    app.dependency_overrides[notifier] = lambda: fake
    return fake


@pytest.fixture
def orders():
    """A fake order-service receiving webhooks."""
    with respx.mock(base_url=ORDERS, assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def client(fake_notifier):
    with TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY}) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def intent_body(**overrides) -> dict:
    return {
        "order_ref": "order-1",
        "customer_id": 7,
        "customer_name": "Asha Rao",
        "receipt_email": "asha@example.in",
        "amount_paise": 1_874_666,
        "description": "Suraksha Car Protect Comprehensive",
    } | overrides
