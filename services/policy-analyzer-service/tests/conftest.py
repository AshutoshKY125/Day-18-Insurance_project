"""Test fixtures: in-memory DB, test secrets, PDF factories."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AZURE_STORAGE_CONNECTION_STRING"] = ""  # tests use an in-memory store

import io
from xml.sax.saxutils import escape

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

from app.database import Base, SessionLocal, engine
from app.main import app
from app.samples.build import SAMPLES, render

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
SPECS = {s.name: s for s in SAMPLES}


def make_pdf(*paragraphs: str, pages: int = 1) -> bytes:
    """A small text PDF; ``pages`` > 1 repeats the paragraphs on each page."""
    styles = getSampleStyleSheet()
    story: list = []
    for page in range(pages):
        story += [Paragraph(escape(p), styles["BodyText"]) for p in paragraphs]
        if page < pages - 1:
            story.append(PageBreak())
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, invariant=True).build(story)
    return buffer.getvalue()


@pytest.fixture(scope="session")
def sample_pdf():
    """``sample_pdf("health_02_budget")`` -> (pdf bytes, answer key). Cached per session."""
    cache: dict[str, tuple[bytes, dict]] = {}

    def get(name: str) -> tuple[bytes, dict]:
        if name not in cache:
            cache[name] = render(SPECS[name])
        return cache[name]

    return get


@pytest.fixture(autouse=True)
def _fresh_database():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY})


@pytest.fixture
def as_user(client):
    """Headers the gateway would add for a logged-in user."""

    def headers(user_id: int = 1) -> dict[str, str]:
        return {"X-User-Id": str(user_id)}

    return headers


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
