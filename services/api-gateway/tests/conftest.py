"""Gateway test fixtures. Upstream services are faked with respx (no real network)."""

import os

os.environ["JWT_SECRET"] = "test-jwt-secret-" + "x" * 32
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["AUTH_SERVICE_URL"] = "http://auth.test"
os.environ["CATALOGUE_SERVICE_URL"] = "http://catalogue.test"
os.environ["VEHICLE_SERVICE_URL"] = "http://vehicles.test"
os.environ["ANALYZER_SERVICE_URL"] = "http://analyzer.test"
os.environ["ADVISOR_SERVICE_URL"] = "http://advisor.test"
os.environ["ORDER_SERVICE_URL"] = "http://orders.test"
os.environ["PAYMENT_SERVICE_URL"] = "http://payments.test"
os.environ["NOTIFICATION_SERVICE_URL"] = "http://notifications.test"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["ADMIN_AUDIT_PATH"] = str(
    __import__("pathlib").Path(__import__("tempfile").gettempdir()) / "insurewise-test-admin.jsonl"
)

from datetime import UTC, datetime, timedelta

import jwt
import pytest
import respx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

JWT_SECRET = os.environ["JWT_SECRET"]
INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
AUTH_URL = os.environ["AUTH_SERVICE_URL"]


def make_token(
    sub: str = "7",
    role: str = "customer",
    *,
    expires_in: timedelta = timedelta(minutes=15),
    secret: str = JWT_SECRET,
    token_type: str = "access",  # noqa: S107 - a JWT "type" claim, not a password
    **extra,
) -> str:
    """Build a JWT exactly as auth-service does (the shared token contract)."""
    now = datetime.now(UTC)
    claims = {
        "sub": sub,
        "role": role,
        "type": token_type,
        "iss": "insurewise-auth",
        "aud": "insurewise",
        "iat": now,
        "exp": now + expires_in,
    } | extra
    return jwt.encode(claims, secret, algorithm="HS256")


@pytest.fixture
def make_client():
    """Factory: ``make_client(rate_limit_auth_per_minute=3)`` builds an app with overrides.

    Entering the TestClient context runs the lifespan (creates the upstream HTTP clients).
    """
    opened: list[TestClient] = []

    def _make(**overrides) -> TestClient:
        client = TestClient(create_app(Settings(**overrides)), raise_server_exceptions=False)
        client.__enter__()
        opened.append(client)
        return client

    yield _make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


@pytest.fixture
def auth_upstream():
    """A fake auth-service. Unmatched requests fail loudly instead of hitting the network."""
    with respx.mock(base_url=AUTH_URL, assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def upstreams():
    """Fakes for every upstream at once: ``upstreams.get("http://catalogue.test/...")``."""
    with respx.mock(assert_all_called=False) as mock:
        yield mock
