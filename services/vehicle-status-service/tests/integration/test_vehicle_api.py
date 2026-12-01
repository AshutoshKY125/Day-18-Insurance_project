import pytest

from app.models import Vehicle


def _status(client, number: str):
    return client.get(f"/api/v1/vehicles/{number}/insurance-status")


@pytest.mark.parametrize(
    ("number", "status", "label"),
    [
        ("MH12AB1234", "active", "Insured"),
        ("KA05MJ2024", "expiring_soon", "Expiring soon"),
        ("DL3CAB0001", "expired", "Expired"),
        ("TN09XY9999", "not_insured", "No insurance found"),
        ("22BH1234AA", "active", "Insured"),
    ],
)
def test_demo_vehicles(client, seeded, number, status, label):
    response = _status(client, number)
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == status
    assert body["status_label"] == label
    assert body["message"]
    assert body["disclaimer"].startswith("Demo data")


def test_active_vehicle_details(client, seeded):
    body = _status(client, "MH12AB1234").get_json()
    assert body["days_remaining"] == 200
    assert body["vehicle"]["state"] == "Maharashtra"
    assert body["vehicle"]["rto"] == "MH12"
    assert body["policy"]["insurer"] == "Suraksha General Insurance"
    assert "****" in body["policy"]["policy_number"]
    assert list(body)[:3] == ["registration_number", "status", "status_label"]  # order kept


def test_owner_name_is_never_exposed(client, seeded, db):
    owner = db.query(Vehicle).filter_by(registration_number="MH12AB1234").one().owner_name
    response = _status(client, "MH12AB1234")
    assert owner not in response.get_data(as_text=True)
    assert response.get_json()["vehicle"]["owner"].endswith("***")


def test_user_friendly_formats_are_accepted(client, seeded):
    response = _status(client, "mh 12 ab 1234")
    assert response.status_code == 200
    assert response.get_json()["registration_number"] == "MH12AB1234"


def test_expired_vehicle_gets_legal_and_ncb_advice(client, seeded):
    body = _status(client, "DL3CAB0001").get_json()
    assert body["days_since_expiry"] == 45
    assert any("Motor Vehicles Act" in a for a in body["advice"])
    assert any("no-claim bonus" in a for a in body["advice"])


def test_unknown_vehicle_is_404(client, seeded):
    response = _status(client, "KA01AB0001")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "VEHICLE_NOT_FOUND"


def test_malformed_number_is_422_with_examples(client, seeded):
    response = _status(client, "NOTAPLATE")
    assert response.status_code == 422
    error = response.get_json()["error"]
    assert error["code"] == "INVALID_REGISTRATION_NUMBER"
    assert "MH12AB1234" in error["details"]["examples"]
    assert "X-Request-ID" in response.headers


def test_internal_key_required_on_api_only(anonymous_client, seeded):
    response = _status(anonymous_client, "MH12AB1234")
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "INVALID_INTERNAL_KEY"
    assert anonymous_client.get("/health").status_code == 200
    assert anonymous_client.get("/ready").get_json()["checks"] == {"database": "ok"}


def test_wrong_method_is_405_envelope(client, seeded):
    response = client.post("/api/v1/vehicles/MH12AB1234/insurance-status")
    assert response.status_code == 405
    assert response.get_json()["error"]["code"] == "METHOD_NOT_ALLOWED"
