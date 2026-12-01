from datetime import timedelta

import jwt
import pytest

from app.auth import authenticate
from app.config import get_settings
from insurewise_common.errors import UnauthorizedError
from tests.conftest import make_token


@pytest.fixture
def settings():
    return get_settings()


def test_no_header_means_guest(settings):
    assert authenticate(None, settings) is None
    assert authenticate("", settings) is None


def test_valid_token(settings):
    identity = authenticate(f"Bearer {make_token('42', 'admin')}", settings)
    assert (identity.user_id, identity.role) == (42, "admin")


def test_scheme_is_case_insensitive(settings):
    assert authenticate(f"bearer {make_token()}", settings).user_id == 7


@pytest.mark.parametrize("header", ["Basic abc", "Bearer", "Bearer   ", "Token xyz"])
def test_malformed_header(settings, header):
    with pytest.raises(UnauthorizedError) as info:
        authenticate(header, settings)
    assert info.value.code == "INVALID_TOKEN"
    assert info.value.headers["WWW-Authenticate"].startswith("Bearer")


def test_expired_token_has_its_own_code(settings):
    token = make_token(expires_in=timedelta(minutes=-5))
    with pytest.raises(UnauthorizedError) as info:
        authenticate(f"Bearer {token}", settings)
    assert info.value.code == "TOKEN_EXPIRED"


def test_small_clock_skew_tolerated(settings):
    token = make_token(expires_in=timedelta(seconds=-3))  # 3 s late, leeway is 10 s
    assert authenticate(f"Bearer {token}", settings) is not None


@pytest.mark.parametrize(
    "token",
    [
        make_token(secret="attacker-secret-" + "z" * 32),  # forged signature
        make_token(token_type="refresh"),  # wrong token kind
        make_token(sub="not-a-number"),
        make_token(aud="someone-else"),
        make_token(iss="evil-issuer"),
        "not.a.jwt",
    ],
)
def test_invalid_tokens(settings, token):
    with pytest.raises(UnauthorizedError) as info:
        authenticate(f"Bearer {token}", settings)
    assert info.value.code == "INVALID_TOKEN"


def test_alg_none_is_rejected(settings):
    unsigned = jwt.encode(
        {"sub": "1", "type": "access", "iss": "insurewise-auth", "aud": "insurewise"},
        key=None,
        algorithm="none",
    )
    with pytest.raises(UnauthorizedError):
        authenticate(f"Bearer {unsigned}", settings)
