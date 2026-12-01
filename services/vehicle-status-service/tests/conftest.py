"""Test fixtures for the Flask service."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"

import pytest

from app.database import Base, SessionLocal, db_session, engine
from app.main import create_app
from app.seed import seed

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]


@pytest.fixture(autouse=True)
def _fresh_database():
    Base.metadata.create_all(engine)
    yield
    db_session.remove()
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded() -> None:
    seed()


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    """Flask test client that always sends the internal key, like the gateway does.

    ``environ_base`` adds WSGI environ values to every request; HTTP headers appear in
    the environ as HTTP_<NAME> with dashes turned into underscores.
    """
    test_client = app.test_client()
    test_client.environ_base["HTTP_X_INTERNAL_KEY"] = INTERNAL_KEY
    return test_client


@pytest.fixture
def anonymous_client(app):
    return app.test_client()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
