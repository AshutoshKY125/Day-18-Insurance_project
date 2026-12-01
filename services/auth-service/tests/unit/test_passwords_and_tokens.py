from datetime import timedelta

import jwt
import pytest

from app.services.passwords import hash_password, verify_password, verify_password_or_dummy
from app.services.tokens import (
    create_access_token,
    decode_access_token,
    hash_refresh_token,
    new_refresh_token,
)
from insurewise_common.db import utcnow


def test_hash_is_argon2id_and_salted():
    first, second = hash_password("Password@123"), hash_password("Password@123")
    assert first.startswith("$argon2id$")
    assert first != second  # different random salt every time
    assert verify_password("Password@123", first)
    assert not verify_password("password@123", first)


def test_dummy_verification_always_fails():
    assert verify_password_or_dummy("anything", None) is False


def test_access_token_round_trip(settings):
    issued = create_access_token(user_id=7, role="admin", settings=settings)
    claims = decode_access_token(issued.token, settings)
    assert claims["sub"] == "7"
    assert claims["role"] == "admin"
    assert claims["type"] == "access"
    assert claims["iss"] == "insurewise-auth"
    assert claims["aud"] == "insurewise"
    assert issued.expires_in == 15 * 60


def test_expired_token_rejected(settings):
    past = utcnow() - timedelta(hours=1)
    issued = create_access_token(user_id=1, role="customer", settings=settings, now=past)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(issued.token, settings)


def test_tampered_token_rejected(settings):
    token = create_access_token(user_id=1, role="customer", settings=settings).token
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload}.{signature[:-2]}AA"
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(forged, settings)


def test_token_signed_with_other_secret_rejected(settings):
    claims = {"sub": "1", "type": "access", "iss": "insurewise-auth", "aud": "insurewise"}
    claims |= {"iat": utcnow(), "exp": utcnow() + timedelta(minutes=5)}
    token = jwt.encode(claims, "attacker-secret-" + "z" * 32, algorithm="HS256")
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token, settings)


def test_alg_none_token_rejected(settings):
    claims = {"sub": "1", "type": "access", "iss": "insurewise-auth", "aud": "insurewise"}
    claims |= {"iat": utcnow(), "exp": utcnow() + timedelta(minutes=5)}
    unsigned = jwt.encode(claims, key=None, algorithm="none")
    with pytest.raises(jwt.InvalidAlgorithmError):
        decode_access_token(unsigned, settings)


def test_wrong_audience_and_type_rejected(settings):
    secret = settings.jwt_secret.get_secret_value()
    base = {"sub": "1", "iss": "insurewise-auth", "iat": utcnow()}
    base["exp"] = utcnow() + timedelta(minutes=5)
    wrong_aud = jwt.encode(base | {"aud": "someone-else", "type": "access"}, secret)
    with pytest.raises(jwt.InvalidAudienceError):
        decode_access_token(wrong_aud, settings)
    wrong_type = jwt.encode(base | {"aud": "insurewise", "type": "refresh"}, secret)
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(wrong_type, settings)


def test_refresh_tokens_are_random_and_hash_is_stable():
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b
    assert len(a) == 64
    assert hash_refresh_token(a) == hash_refresh_token(a)
    assert len(hash_refresh_token(a)) == 64
