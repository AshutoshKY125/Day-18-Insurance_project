import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["INTERNAL_API_KEY"] = "test-internal-key-" + "y" * 32
os.environ["LOG_LEVEL"] = "WARNING"

import pytest

from app.config import get_settings
from app.database import Base, db_session, engine
from app.main import create_app

INTERNAL_KEY = os.environ["INTERNAL_API_KEY"]


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    # Every test writes .eml files into its own temporary folder, never the real outbox.
    monkeypatch.setattr(get_settings(), "outbox_dir", tmp_path / "outbox")
    Base.metadata.create_all(engine)
    yield
    db_session.remove()
    Base.metadata.drop_all(engine)


@pytest.fixture
def client():
    test_client = create_app().test_client()
    test_client.environ_base["HTTP_X_INTERNAL_KEY"] = INTERNAL_KEY
    return test_client


@pytest.fixture
def outbox():
    return get_settings().outbox_dir


def payload(**overrides) -> dict:
    base = {
        "template": "policy_issued",
        "dedupe_key": "policy_issued:order-1",
        "user_id": 7,
        "to": {"email": "asha@example.in", "name": "Asha Rao"},
        "data": {
            "policy_number": "IW/HLT/2026/000001",
            "product_name": "Family Shield",
            "insurer_name": "Prithvi General Insurance",
            "start_date": "01 Dec 2026",
            "end_date": "30 Nov 2027",
            "amount_paise": 2_327_602,
            "free_look_days": 30,
        },
    }
    return base | overrides
