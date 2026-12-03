"""KYC test fixtures: in-memory DB and storage, a fake vision model, sample images."""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AZURE_STORAGE_CONNECTION_STRING"] = ""
os.environ["KYC_AZURE_STORAGE_CONNECTION_STRING"] = ""
os.environ["AZURE_FOUNDRY_ENDPOINT"] = ""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_blob_store, runner
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.samples.scenarios import BUILDERS, Person
from app.services.runner import VerificationRunner
from insurewise_common.blob import InMemoryBlobStore

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]
USER = {"X-User-Id": "7"}
ADMIN = {"X-User-Id": "1", "X-User-Role": "admin"}
PERSON = Person(
    "Asha Verma",
    date(1992, 4, 2),
    "female",
    "9876543210",
    "Flat 2, Sample Residency, Lane 4",
    "Pune",
    "Maharashtra",
    "411045",
)


def clean_ai(**changes: Any) -> dict[str, Any]:
    """A vision answer where everything checks out for PERSON's Aadhaar (K1)."""
    ai = {
        "document": {
            "detected_type": "aadhaar",
            "full_name": "Asha Verma",
            "date_of_birth": "1992-04-02",
            "gender": "female",
            "id_number": "XXXX XXXX 5204",
            "address": "Flat 2, Pune 411045",
            "expiry_date": None,
            "has_face_photo": True,
            "glare": "none",
            "blur": "none",
            "tampering_suspected": False,
            "tampering_signs": [],
            "is_screen_or_photocopy": False,
        },
        "face": {"comparison": "match", "similarity": 88, "notes": "Same features."},
        "liveness": {"gesture_seen": "two_fingers", "single_real_person": "yes", "notes": "V."},
        "summary": "Consistent.",
    }
    for path, value in changes.items():
        section, key = path.split("__")
        ai[section][key] = value
    return ai


class FakeVision:
    model_id = "fake-vision"

    def __init__(self) -> None:
        self.answer: dict[str, Any] = clean_ai()
        self.fail = False
        self.calls: list[list[tuple[str, str]]] = []

    def inspect(self, system: str, text: str, images: list[tuple[str, str]], schema: dict) -> dict:
        self.calls.append(images)
        if self.fail:
            raise TimeoutError("vision timed out")
        return self.answer


class Fakes:
    def __init__(self) -> None:
        self.store = InMemoryBlobStore()
        self.model = FakeVision()


@pytest.fixture(autouse=True)
def _fresh_database():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.dependency_overrides.clear()


@pytest.fixture
def fakes(monkeypatch) -> Fakes:
    f = Fakes()
    # Always ask for the V sign, so the fake model's "two_fingers" answer matches.
    monkeypatch.setattr("app.services.applications.secrets.choice", lambda _: "two_fingers")
    app.dependency_overrides[get_blob_store] = lambda: f.store
    app.dependency_overrides[runner] = lambda: VerificationRunner(
        SessionLocal, f.model, f.store, get_settings()
    )
    return f


@pytest.fixture
def client(fakes) -> TestClient:
    return TestClient(app, headers={"X-Internal-Key": INTERNAL_KEY})


def sample(key: str = "K1"):
    return BUILDERS[key](PERSON, date(2026, 12, 3))


def apply(client: TestClient, key: str = "K1", *, submit: bool = True) -> dict[str, Any]:
    """Run the wizard through the API for a scenario."""
    s = sample(key)
    created = client.post("/api/v1/kyc/applications", json=s.form, headers=USER)
    assert created.status_code == 201, created.text
    url = f"/api/v1/kyc/applications/{created.json()['id']}"
    up = client.post(
        f"{url}/id-document",
        data={"side": "front"},
        files={"file": ("id.jpg", s.id_front, "image/jpeg")},
        headers=USER,
    )
    assert up.status_code == 200, up.text
    code = client.post(f"{url}/challenge", headers=USER).json()["challenge"]["code"]
    selfie = client.post(
        f"{url}/selfie",
        data={"challenge_code": code},
        files={"file": ("selfie.jpg", s.selfie_for(code), "image/jpeg")},
        headers=USER,
    )
    assert selfie.status_code == 200, selfie.text
    if submit:
        assert client.post(f"{url}/submit", headers=USER).status_code == 202
    return client.get(url, headers=USER).json()
