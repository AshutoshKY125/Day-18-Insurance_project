"""Test fixtures: in-memory DB, test secrets, profile factory, fake catalogue."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
from fastapi.testclient import TestClient

from app.api.deps import catalogue_client
from app.database import Base, SessionLocal, engine
from app.main import app
from app.schemas import ProductSuggestion, ProfileIn

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
LAKH = 100_000 * 100

EXAMPLE = ProfileIn.model_config["json_schema_extra"]["example"]


def profile(**overrides) -> ProfileIn:
    return ProfileIn.model_validate(EXAMPLE | overrides)


def suggestion(slug: str, premium_paise: int) -> ProductSuggestion:
    return ProductSuggestion(
        slug=slug,
        name=slug.title(),
        insurer_name="Abhay Life Insurance",
        claim_settlement_ratio="99.06%",
        annual_premium_paise=premium_paise,
        annual_premium_display="x",
    )


class FakeCatalogue:
    """Stands in for CatalogueClient in API tests (no HTTP at all)."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def suggest_term(self, profile, life):
        if self.fail:
            raise TimeoutError
        return [suggestion("abhay-life-smart-term", 1_500_000)] if life.needed else []

    async def suggest_health(self, profile, health):
        return [suggestion("prithvi-family-shield", 2_000_000)]


@pytest.fixture(autouse=True)
def _fresh_database():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    app.dependency_overrides[catalogue_client] = FakeCatalogue
    with TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY}) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
