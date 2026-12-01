"""Shared test fixtures.

Environment variables are set BEFORE the app is imported, because ``app.database``
creates its engine at import time from the settings. Real environment variables beat
.env files, so these test values always win over your local secrets.
"""

import os

os.environ["DATABASE_URL"] = "sqlite://"  # in-memory database, recreated for every test
os.environ["JWT_SECRET"] = "test-jwt-secret-" + "x" * 32
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"

# Ruff's E402 ("import not at top") deliberately allows os.environ changes before imports.
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_notifier
from app.config import Settings, get_settings
from app.database import Base, SessionLocal, engine
from app.main import app

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
DEMO_PASSWORD = "Password@123"


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def send(self, template: str, **kwargs) -> bool:
        self.sent.append((template, kwargs))
        return True


@pytest.fixture(autouse=True)
def _fresh_database():
    """Every test starts with empty tables, so tests can never depend on each other."""
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def notifier() -> FakeNotifier:
    """Never call a real notification-service from tests."""
    fake = FakeNotifier()
    app.dependency_overrides[get_notifier] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_notifier, None)


@pytest.fixture
def client() -> TestClient:
    """A client that behaves like the gateway: it always sends the internal key."""
    return TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY})


@pytest.fixture
def anonymous_client() -> TestClient:
    """A client that reached the service directly, without the internal key."""
    return TestClient(app)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def registered(client) -> dict:
    """Register one user through the API and return the response body."""
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Asha.Rao@Example.in",
            "password": DEMO_PASSWORD,
            "full_name": "  Asha   Rao ",
            "phone": "9876543210",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()
