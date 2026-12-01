import re

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app import seed as seed_module
from app.models import User
from app.schemas import LoginRequest, RegisterRequest

VALID = {"email": "a@example.in", "password": "Password@123", "full_name": "Asha Rao"}
FINGERPRINT_USER_3 = "isaac.bakshi26@outlook.com"
FINGERPRINT_USER_50 = "gavin.batta97@gmail.com"


def test_register_normalises_email_and_name():
    data = RegisterRequest(**(VALID | {"email": "  Asha@Example.IN ", "full_name": " Asha   Rao "}))
    assert data.email == "asha@example.in"
    assert data.full_name == "Asha Rao"


@pytest.mark.parametrize("password", ["short1A", "onlyletters", "1234567890", "x" * 129])
def test_weak_or_oversized_passwords_rejected(password):
    with pytest.raises(ValidationError):
        RegisterRequest(**(VALID | {"password": password}))


@pytest.mark.parametrize("phone", ["5876543210", "987654321", "+919876543210", "98765abcde"])
def test_invalid_indian_mobiles_rejected(phone):
    with pytest.raises(ValidationError):
        RegisterRequest(**(VALID | {"phone": phone}))


@pytest.mark.parametrize("email", ["not-an-email", "a@", "@b.com"])
def test_invalid_emails_rejected(email):
    with pytest.raises(ValidationError):
        LoginRequest(email=email, password="x")


def test_settings_reject_short_secrets(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("JWT_SECRET", "too-short")
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings()


def test_build_users_is_deterministic_and_valid():
    first, second = seed_module.build_users(), seed_module.build_users()
    assert first == second
    assert len(first) == seed_module.TOTAL_USERS
    assert len({u["email"] for u in first}) == seed_module.TOTAL_USERS
    phones = [u["phone"] for u in first if u["phone"]]
    assert all(re.fullmatch(r"[6-9]\d{9}", p) for p in phones)
    assert sum(u["role"] == "admin" for u in first) == 1
    assert [u["id"] for u in first] == list(range(1, seed_module.TOTAL_USERS + 1))


def test_dataset_fingerprint_is_stable():
    """Guards against accidental reordering of random calls (which silently changes data
    that other services' seeds depend on). If you change the generator ON PURPOSE, update
    these values and re-seed every service."""
    users = seed_module.build_users()
    assert users[0]["email"] == "demo@insurewise.in"
    assert users[2]["email"] == FINGERPRINT_USER_3
    assert users[-1]["email"] == FINGERPRINT_USER_50


def test_seed_skips_ids_already_taken(db, monkeypatch):
    monkeypatch.setattr(seed_module, "hash_password", lambda p: "fake-hash")
    db.add(User(id=3, email="early.signup@example.in", full_name="Early", password_hash="h"))
    db.commit()
    assert seed_module.seed() == seed_module.TOTAL_USERS - 1


def test_seed_is_idempotent_and_reset_works(db, monkeypatch):
    # Argon2 is slow on purpose; a fake hash keeps this test fast.
    monkeypatch.setattr(seed_module, "hash_password", lambda p: "fake-hash")
    assert seed_module.seed() == seed_module.TOTAL_USERS
    assert seed_module.seed() == 0
    assert seed_module.seed(reset=True) == seed_module.TOTAL_USERS
    assert db.scalar(select(func.count()).select_from(User)) == seed_module.TOTAL_USERS
