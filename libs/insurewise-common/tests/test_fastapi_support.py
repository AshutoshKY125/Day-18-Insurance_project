import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine

from insurewise_common.errors import NotFoundError, RateLimitedError
from insurewise_common.fastapi_support import (
    admin_user_dependency,
    build_health_router,
    current_user_dependency,
    install_common,
    internal_key_guard,
)
from insurewise_common.health import sqlalchemy_check
from insurewise_common.security import CurrentUser

KEY = "test-internal-key"


class Item(BaseModel):
    name: str
    price_paise: int


def _broken_check() -> None:
    raise RuntimeError("db down")


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    install_common(app)
    engine = create_engine("sqlite://")
    app.include_router(build_health_router("demo", {"database": sqlalchemy_check(engine)}))

    require_user = current_user_dependency(lambda: KEY)
    optional_user = current_user_dependency(lambda: KEY, required=False)

    @app.get("/missing")
    async def missing():
        raise NotFoundError("Policy not found", code="POLICY_NOT_FOUND")

    @app.get("/limited")
    async def limited():
        raise RateLimitedError(headers={"Retry-After": "7"})

    @app.get("/crash")
    async def crash():
        raise RuntimeError("secret internals")

    @app.post("/items")
    async def create(item: Item):
        return item

    @app.get("/internal", dependencies=[Depends(internal_key_guard(lambda: KEY))])
    async def internal():
        return {"ok": True}

    @app.get("/me")
    async def me(user: CurrentUser = Depends(require_user)):
        return {"id": user.id, "role": user.role}

    @app.get("/admin-only")
    async def admin_only(user: CurrentUser = Depends(admin_user_dependency(lambda: KEY))):
        return {"id": user.id}

    @app.get("/maybe-me")
    async def maybe_me(user: CurrentUser | None = Depends(optional_user)):
        return {"id": user.id if user else None}

    # raise_server_exceptions=False: behave like a real server and return the 500 response.
    return TestClient(app, raise_server_exceptions=False)


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok", "service": "demo"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"database": "ok"}


def test_ready_returns_503_when_a_check_fails():
    app = FastAPI()
    app.include_router(build_health_router("demo", {"database": _broken_check}))
    response = TestClient(app).get("/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_request_id_generated_and_echoed(client):
    generated = client.get("/health").headers["X-Request-ID"]
    assert len(generated) == 32
    echoed = client.get("/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"]
    assert echoed == "abc-123"


def test_unsafe_request_id_is_replaced(client):
    rid = client.get("/health", headers={"X-Request-ID": "bad id with spaces"}).headers[
        "X-Request-ID"
    ]
    assert rid != "bad id with spaces"


def test_app_error_uses_envelope(client):
    response = client.get("/missing", headers={"X-Request-ID": "rid-1"})
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "POLICY_NOT_FOUND",
            "message": "Policy not found",
            "details": {},
            "request_id": "rid-1",
        }
    }


def test_app_error_headers_are_sent(client):
    response = client.get("/limited")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "7"
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def test_unknown_route_uses_envelope(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_validation_error_hides_input(client):
    response = client.post("/items", json={"name": "x", "price_paise": "lots"})
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    field = body["details"]["fields"][0]
    assert field["loc"] == ["body", "price_paise"]
    assert "input" not in field


def test_unexpected_error_is_500_without_leaking(client):
    response = client.get("/crash")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internals" not in response.text
    assert "X-Request-ID" in response.headers


def test_internal_key_guard(client):
    assert client.get("/internal").status_code == 401
    assert client.get("/internal", headers={"X-Internal-Key": "wrong"}).status_code == 401
    assert client.get("/internal", headers={"X-Internal-Key": KEY}).json() == {"ok": True}


def test_current_user_requires_header_and_key(client):
    assert client.get("/me").status_code == 401
    # Identity header without the internal key is a forgery attempt: rejected.
    assert client.get("/me", headers={"X-User-Id": "7"}).status_code == 401
    ok = client.get(
        "/me", headers={"X-User-Id": "7", "X-User-Role": "admin", "X-Internal-Key": KEY}
    )
    assert ok.json() == {"id": 7, "role": "admin"}


def test_security_schemes_appear_in_openapi(client):
    schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]
    assert schemes["InternalKey"]["name"] == "X-Internal-Key"
    assert schemes["UserId"]["name"] == "X-User-Id"


def test_optional_user(client):
    assert client.get("/maybe-me").json() == {"id": None}
    headers = {"X-User-Id": "3", "X-Internal-Key": KEY}
    assert client.get("/maybe-me", headers=headers).json() == {"id": 3}


def test_admin_dependency_checks_the_role(client):
    def call(role: str):
        headers = {"X-User-Id": "3", "X-User-Role": role, "X-Internal-Key": KEY}
        return client.get("/admin-only", headers=headers)

    assert call("admin").json() == {"id": 3}
    forbidden = call("customer")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "ADMIN_ONLY"
    assert client.get("/admin-only").status_code == 401


def test_access_reason_and_self_decision_guardrails():
    import pytest

    from insurewise_common.errors import BadRequestError, ForbiddenError
    from insurewise_common.fastapi_support import access_reason, forbid_self_decision
    from insurewise_common.security import CurrentUser

    with pytest.raises(BadRequestError) as info:
        access_reason("why")
    assert info.value.code == "ACCESS_REASON_REQUIRED"
    assert access_reason("  Customer called about refund  ") == "Customer called about refund"
    officer = CurrentUser(id=5, role="admin")
    forbid_self_decision(6, officer)  # someone else's case: fine
    with pytest.raises(ForbiddenError) as info:
        forbid_self_decision(5, officer)
    assert info.value.code == "SELF_DECISION_FORBIDDEN"
