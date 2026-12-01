import pytest
from flask import Flask, request
from pydantic import BaseModel

from insurewise_common.errors import ConflictError
from insurewise_common.flask_support import (
    build_health_blueprint,
    get_current_user,
    install_common,
    require_internal_key,
)

KEY = "test-internal-key"


class Lookup(BaseModel):
    registration_number: str


def _broken_check() -> None:
    raise RuntimeError("db down")


@pytest.fixture
def client():
    app = Flask(__name__)
    install_common(app)
    app.register_blueprint(build_health_blueprint("demo"))

    @app.get("/conflict")
    def conflict():
        raise ConflictError("Already exists", code="DUPLICATE", headers={"X-Hint": "login"})

    @app.post("/lookup")
    def lookup():
        data = Lookup.model_validate(request.get_json())
        return {"reg": data.registration_number}

    @app.get("/crash")
    def crash():
        raise RuntimeError("secret internals")

    @app.get("/internal")
    @require_internal_key(lambda: KEY)
    def internal():
        return {"ok": True}

    @app.get("/me")
    def me():
        user = get_current_user(lambda: KEY)
        return {"id": user.id}

    @app.get("/maybe-me")
    def maybe_me():
        user = get_current_user(lambda: KEY, required=False)
        return {"id": user.id if user else None}

    return app.test_client()


def test_health_and_ready(client):
    assert client.get("/health").get_json() == {"status": "ok", "service": "demo"}
    assert client.get("/ready").get_json()["status"] == "ready"


def test_ready_503_when_check_fails():
    app = Flask(__name__)
    app.register_blueprint(build_health_blueprint("demo", {"db": _broken_check}))
    response = app.test_client().get("/ready")
    assert response.status_code == 503
    assert response.get_json()["checks"] == {"db": "fail"}


def test_request_id_round_trip(client):
    assert client.get("/health", headers={"X-Request-ID": "abc"}).headers["X-Request-ID"] == "abc"
    assert len(client.get("/health").headers["X-Request-ID"]) == 32


def test_app_error_envelope(client):
    response = client.get("/conflict", headers={"X-Request-ID": "r1"})
    assert response.status_code == 409
    assert response.headers["X-Hint"] == "login"
    assert response.get_json()["error"] == {
        "code": "DUPLICATE",
        "message": "Already exists",
        "details": {},
        "request_id": "r1",
    }


def test_pydantic_validation_is_422(client):
    response = client.post("/lookup", json={})
    assert response.status_code == 422
    field = response.get_json()["error"]["details"]["fields"][0]
    assert field["loc"] == ["registration_number"]
    assert "input" not in field


def test_unknown_route_and_method(client):
    assert client.get("/nope").get_json()["error"]["code"] == "NOT_FOUND"
    assert client.delete("/health").get_json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_unexpected_error(client):
    response = client.get("/crash")
    assert response.status_code == 500
    assert b"secret internals" not in response.data
    assert "X-Request-ID" in response.headers


def test_internal_key(client):
    assert client.get("/internal").status_code == 401
    assert client.get("/internal", headers={"X-Internal-Key": KEY}).get_json() == {"ok": True}


def test_current_user(client):
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"X-User-Id": "5"}).status_code == 401
    ok = client.get("/me", headers={"X-User-Id": "5", "X-Internal-Key": KEY})
    assert ok.get_json() == {"id": 5}
    assert client.get("/maybe-me").get_json() == {"id": None}
