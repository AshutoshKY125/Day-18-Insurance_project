from fastapi.testclient import TestClient

from app.api.deps import catalogue_client
from app.main import app
from app.seed import seed
from tests.conftest import EXAMPLE, FakeCatalogue

URL = "/api/v1/advisor/plans"


def _user(user_id: int = 1) -> dict:
    return {"X-User-Id": str(user_id)}


def test_guest_gets_a_plan_with_suggestions_but_nothing_saved(client):
    response = client.post(URL, json=EXAMPLE)
    assert response.status_code == 200
    plan = response.json()
    assert plan["saved"] is False and plan["id"] is None
    assert plan["headline"] == "Your first priority: add ₹20 lakh of health cover."
    assert plan["life"]["recommended_display"] == "₹1.7 crore"
    assert plan["suggestions"]["available"] is True
    assert plan["suggestions"]["life"][0]["slug"] == "abhay-life-smart-term"
    assert plan["disclaimer"]


def test_suggestions_can_be_skipped(client):
    plan = client.post(URL, params={"suggestions": "false"}, json=EXAMPLE).json()
    assert plan["suggestions"] == {
        "available": False,
        "note": "Not requested.",
        "life": [],
        "health": [],
    }


def test_catalogue_failure_still_returns_the_plan(client):
    app.dependency_overrides[catalogue_client] = lambda: FakeCatalogue(fail=True)
    plan = client.post(URL, json=EXAMPLE).json()
    assert plan["suggestions"]["available"] is False
    assert plan["life"]["needed"] is True


def test_logged_in_plan_is_saved_listed_and_private(client):
    response = client.post(URL, json=EXAMPLE, headers=_user(7))
    assert response.status_code == 201
    saved = response.json()
    assert saved["saved"] is True

    listing = client.get(URL, headers=_user(7)).json()
    assert listing["total"] == 1
    assert listing["items"][0]["life_cover_paise"] == saved["life"]["recommended_cover_paise"]
    assert client.get(f"{URL}/{saved['id']}", headers=_user(7)).json() == saved

    assert client.get(f"{URL}/{saved['id']}", headers=_user(8)).status_code == 404
    assert client.delete(f"{URL}/{saved['id']}", headers=_user(8)).status_code == 404
    assert client.delete(f"{URL}/{saved['id']}", headers=_user(7)).status_code == 204
    assert client.get(f"{URL}/{saved['id']}", headers=_user(7)).status_code == 404


def test_history_requires_login(client):
    assert client.get(URL).status_code == 401


def test_invalid_profile_is_422_without_echoing_values(client):
    bad = EXAMPLE | {"has_spouse": False, "spouse_annual_income_paise": 123456789}
    response = client.post(URL, json=bad)
    assert response.status_code == 422
    assert "123456789" not in response.text


def test_assumptions_endpoint(client):
    response = client.get("/api/v1/advisor/assumptions")
    assert response.status_code == 200
    assert response.json()["values"]["expense_continuation_percent"] == 70
    assert response.headers["Cache-Control"] == "public, max-age=3600"


def test_internal_key_required():
    with TestClient(app) as anonymous:
        assert anonymous.post(URL, json=EXAMPLE).status_code == 401
        assert anonymous.get("/ready").json()["checks"] == {"database": "ok"}


def test_seed_is_idempotent():
    assert seed() == 1
    assert seed() == 0
    assert seed(reset=True) == 1
