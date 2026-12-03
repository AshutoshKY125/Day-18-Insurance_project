"""Claims test fixtures: in-memory DB, fake order/catalogue clients, fake model and storage."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AZURE_STORAGE_CONNECTION_STRING"] = ""
os.environ["AZURE_FOUNDRY_ENDPOINT"] = ""  # never call a real model from tests

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import clients, get_blob_store, notifier, runner
from app.clients.services import Clients
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.samples.scenarios import BUILDERS
from app.services.runner import AssessmentRunner
from insurewise_common.blob import InMemoryBlobStore
from insurewise_common.clock import today_ist
from insurewise_common.errors import NotFoundError

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
USER = {"X-User-Id": "7"}
ADMIN = {"X-User-Id": "1", "X-User-Role": "admin"}


def make_policy(category: str = "health", **overrides: Any) -> dict[str, Any]:
    start = today_ist() - timedelta(days=1)
    policy = {
        "order_id": f"order-{category}",
        "user_id": 7,
        "status": "issued",
        "category": category,
        "plan_type": "family_floater" if category == "health" else "comprehensive",
        "product_slug": "prithvi-family-shield",
        "product_name": "Prithvi Family Shield",
        "insurer_name": "Prithvi General Insurance",
        "policy_number": "IW/HLT/2026/000042" if category == "health" else "IW/CAR/2026/000043",
        "cover_start": start.isoformat(),
        "cover_end": (start + timedelta(days=364)).isoformat(),
        "sum_insured_paise": 50_000_000 if category == "health" else 40_000_000,
        "vehicle_registration_number": None if category == "health" else "MH30SD5978",
        "proposer_name": "Asha Verma",
        "proposer_date_of_birth": "1995-04-02",
        "buyer_name": "Asha Verma",
        "buyer_email": "asha@example.in",
        "total_premium_paise": 2_000_000,
    }
    return policy | overrides


class FakeOrders:
    def __init__(self) -> None:
        self.policies = {
            p["order_id"]: p for p in (make_policy("health"), make_policy("motor_car"))
        }

    def policy(self, order_id: str) -> dict[str, Any]:
        if order_id not in self.policies:
            raise NotFoundError("Policy not found.", code="POLICY_NOT_FOUND")
        return self.policies[order_id]


class FakeCatalogue:
    def brochure(self, slug: str) -> dict[str, Any]:
        return {
            "sections": [
                {
                    "title": "Waiting periods",
                    "lines": [
                        {"n": 1, "text": "Initial waiting period: 30 days, except accidents."},
                        {"n": 2, "text": "Pre-existing diseases: covered after 36 months."},
                    ],
                }
            ]
        }


class FakeModel:
    """Returns a canned answer; records what it was asked."""

    model_id = "fake-gpt"

    def __init__(self) -> None:
        self.answer: dict[str, Any] | None = None
        self.fail = False
        self.calls: list[str] = []

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(user)
        if self.fail:
            raise TimeoutError("model timed out")
        assert self.answer is not None
        return self.answer


class Fakes:
    def __init__(self) -> None:
        self.orders = FakeOrders()
        self.catalogue = FakeCatalogue()
        self.model = FakeModel()
        self.store = InMemoryBlobStore()
        self.sent: list[tuple[str, dict]] = []


@pytest.fixture(autouse=True)
def _fresh_database():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.dependency_overrides.clear()


@pytest.fixture
def fakes() -> Fakes:
    f = Fakes()

    class Notifier:
        def send(self, template: str, **kwargs: Any) -> bool:
            f.sent.append((template, kwargs))
            return True

    app.dependency_overrides[clients] = lambda: Clients(orders=f.orders, catalogue=f.catalogue)
    app.dependency_overrides[get_blob_store] = lambda: f.store
    app.dependency_overrides[notifier] = lambda: Notifier()
    app.dependency_overrides[runner] = lambda: AssessmentRunner(
        SessionLocal, f.model, f.catalogue, get_settings()
    )
    return f


@pytest.fixture
def client(fakes) -> TestClient:
    return TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY})


def sample(key: str, category: str = "health"):
    """A scenario from app.samples built around the fake policy."""
    policy = make_policy(category)
    return BUILDERS[key](policy, today_ist())


def file_claim(client: TestClient, key: str = "H1", *, submit: bool = True) -> dict[str, Any]:
    """Create a scenario's claim, upload its documents and (optionally) submit it."""
    category = "health" if key.startswith("H") else "motor_car"
    s = sample(key, category)
    created = client.post("/api/v1/claims", json=s.body(f"order-{category}"), headers=USER)
    assert created.status_code == 201, created.text
    claim = created.json()
    for doc_type, name, data in s.documents:
        up = client.post(
            f"/api/v1/claims/{claim['id']}/documents",
            data={"doc_type": doc_type},
            files={"file": (name, data, "application/pdf")},
            headers=USER,
        )
        assert up.status_code == 201, up.text
    if submit:
        response = client.post(
            f"/api/v1/claims/{claim['id']}/submit", json={"declaration": True}, headers=USER
        )
        assert response.status_code == 202, response.text
    return client.get(f"/api/v1/claims/{claim['id']}", headers=USER).json()
