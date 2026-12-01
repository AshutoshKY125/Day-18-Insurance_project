"""Test fixtures: in-memory database, test secrets, a seeded catalogue."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app
from app.seed import seed

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]


@pytest.fixture(autouse=True)
def _fresh_database():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded() -> None:
    """The full demo catalogue (12 insurers, 60 products)."""
    seed()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY})


@pytest.fixture
def anonymous_client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
