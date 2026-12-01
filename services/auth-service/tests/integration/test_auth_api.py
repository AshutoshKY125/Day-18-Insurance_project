from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import RefreshToken, User
from app.services.tokens import decode_access_token, hash_refresh_token
from insurewise_common.db import utcnow
from tests.conftest import DEMO_PASSWORD, INTERNAL_KEY

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


def _login(client, email="asha.rao@example.in", password=DEMO_PASSWORD):
    return client.post(LOGIN, json={"email": email, "password": password})


# ------------------------------------------------------------------------------ register
def test_register_returns_user_and_working_tokens(registered, settings, db):
    user = registered["user"]
    assert user["email"] == "asha.rao@example.in"  # normalised
    assert user["full_name"] == "Asha Rao"
    assert user["role"] == "customer"
    assert "password" not in str(registered).lower().replace("password_hash", "")

    claims = decode_access_token(registered["tokens"]["access_token"], settings)
    assert claims["sub"] == str(user["id"])
    # Only the hash of the refresh token is stored, never the token itself.
    raw = registered["tokens"]["refresh_token"]
    stored = db.scalar(select(RefreshToken))
    assert stored.token_hash == hash_refresh_token(raw)
    assert raw not in stored.token_hash


def test_register_sends_a_welcome_email(registered, notifier):
    template, kwargs = notifier.sent[0]
    assert template == "welcome"
    assert kwargs["to_email"] == "asha.rao@example.in"
    assert kwargs["dedupe_key"] == f"welcome:{registered['user']['id']}"


def test_register_duplicate_email_conflict(client, registered):
    response = client.post(
        REGISTER,
        json={"email": "ASHA.RAO@example.in", "password": "Another123", "full_name": "Copy"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


def test_register_validation_error_never_echoes_password(client):
    response = client.post(
        REGISTER, json={"email": "x@example.in", "password": "secret", "full_name": "X Y"}
    )
    assert response.status_code == 422
    assert "secret" not in response.text


def test_register_cannot_create_admin(client, db):
    client.post(
        REGISTER,
        json={
            "email": "sneaky@example.in",
            "password": "Password@123",
            "full_name": "Sneaky",
            "role": "admin",  # extra field is ignored by the schema
        },
    )
    assert db.scalar(select(User.role)) == "customer"


def test_register_race_is_caught_by_unique_constraint(client, registered, monkeypatch):
    # Simulate two simultaneous sign-ups: the pre-check sees no user, the INSERT then fails.
    from app.repositories import users as user_repo

    monkeypatch.setattr(user_repo, "get_by_email", lambda db, email: None)
    response = client.post(
        REGISTER,
        json={"email": "asha.rao@example.in", "password": "Another123", "full_name": "Twin"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


# --------------------------------------------------------------------------------- login
def test_login_success(client, registered):
    response = _login(client)
    assert response.status_code == 200
    assert response.json()["tokens"]["token_type"] == "bearer"


def test_login_failures_are_indistinguishable(client, registered):
    wrong_password = _login(client, password="WrongPass1")
    unknown_email = _login(client, email="nobody@example.in")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]
    assert wrong_password.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_inactive_user_cannot_log_in(client, registered, db):
    user = db.get(User, registered["user"]["id"])
    user.is_active = False
    db.commit()
    assert _login(client).status_code == 401


# ------------------------------------------------------------------------------- refresh
def test_refresh_rotates_tokens(client, registered):
    old = registered["tokens"]["refresh_token"]
    response = client.post(REFRESH, json={"refresh_token": old})
    assert response.status_code == 200
    new = response.json()["refresh_token"]
    assert new != old
    # The new token works...
    assert client.post(REFRESH, json={"refresh_token": new}).status_code == 200


def test_refresh_reuse_revokes_every_session(client, registered, db):
    first = registered["tokens"]["refresh_token"]
    other_session = _login(client).json()["tokens"]["refresh_token"]
    second = client.post(REFRESH, json={"refresh_token": first}).json()["refresh_token"]

    # An attacker replays the already-used first token:
    replay = client.post(REFRESH, json={"refresh_token": first})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    # ...so every session of this user is now dead, including the legitimate ones.
    for token in (second, other_session):
        assert client.post(REFRESH, json={"refresh_token": token}).status_code == 401
    assert all(t.revoked_at is not None for t in db.scalars(select(RefreshToken)))


def test_refresh_expired_and_unknown(client, registered, db):
    stored = db.scalar(select(RefreshToken))
    stored.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    expired = client.post(REFRESH, json={"refresh_token": registered["tokens"]["refresh_token"]})
    assert expired.json()["error"]["code"] == "REFRESH_TOKEN_EXPIRED"

    unknown = client.post(REFRESH, json={"refresh_token": "x" * 64})
    assert unknown.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


def test_refresh_for_deactivated_user_fails(client, registered, db):
    db.get(User, registered["user"]["id"]).is_active = False
    db.commit()
    response = client.post(REFRESH, json={"refresh_token": registered["tokens"]["refresh_token"]})
    assert response.status_code == 401


# -------------------------------------------------------------------------------- logout
def test_logout_revokes_and_is_idempotent(client, registered):
    token = registered["tokens"]["refresh_token"]
    assert client.post(LOGOUT, json={"refresh_token": token}).status_code == 204
    assert client.post(LOGOUT, json={"refresh_token": token}).status_code == 204
    # A logged-out refresh token is "reused" if presented again.
    assert client.post(REFRESH, json={"refresh_token": token}).status_code == 401


# ------------------------------------------------------------------------------------ me
def test_me_requires_gateway_identity(client, registered):
    assert client.get(ME).status_code == 401
    response = client.get(ME, headers={"X-User-Id": str(registered["user"]["id"])})
    assert response.status_code == 200
    assert response.json()["email"] == "asha.rao@example.in"


def test_me_for_deleted_user_is_404(client):
    response = client.get(ME, headers={"X-User-Id": "999"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "USER_NOT_FOUND"


# ------------------------------------------------------------------- internal & security
@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", LOGIN), ("POST", REGISTER), ("GET", ME), ("GET", "/api/v1/internal/users/1")],
)
def test_every_api_route_requires_internal_key(anonymous_client, method, path):
    # The key check runs before body validation, so even an empty body gets 401, not 422.
    response = anonymous_client.request(method, path, json={})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_INTERNAL_KEY"


def test_internal_user_lookup(client, registered):
    response = client.get(f"/api/v1/internal/users/{registered['user']['id']}")
    assert response.status_code == 200
    assert response.json()["full_name"] == "Asha Rao"


def test_health_and_ready_need_no_key(anonymous_client):
    assert anonymous_client.get("/health").json()["status"] == "ok"
    ready = anonymous_client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"database": "ok"}


def test_openapi_lists_security_schemes(anonymous_client):
    schemes = anonymous_client.get("/openapi.json").json()["components"]["securitySchemes"]
    assert set(schemes) == {"InternalKey", "UserId"}
    assert INTERNAL_KEY not in anonymous_client.get("/openapi.json").text
