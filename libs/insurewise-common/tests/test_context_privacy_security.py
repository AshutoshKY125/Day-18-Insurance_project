import pytest

from insurewise_common.context import (
    get_request_id,
    new_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)
from insurewise_common.errors import UnauthorizedError
from insurewise_common.privacy import mask_email, mask_phone
from insurewise_common.security import keys_match, parse_user, verify_internal_key


def test_new_request_id_is_32_hex_chars():
    rid = new_request_id()
    assert len(rid) == 32
    int(rid, 16)  # raises if not hex


@pytest.mark.parametrize("value", ["abc-123", "a.b_c", "x" * 64])
def test_sanitize_accepts_safe_ids(value):
    assert sanitize_request_id(value) == value


@pytest.mark.parametrize("value", [None, "", "x" * 65, "bad id", 'evil"}\n{', "ünïcode"])
def test_sanitize_rejects_unsafe_ids(value):
    assert sanitize_request_id(value) is None


def test_request_id_context_set_and_reset():
    assert get_request_id() is None
    token = set_request_id("req-1")
    assert get_request_id() == "req-1"
    reset_request_id(token)
    assert get_request_id() is None


@pytest.mark.parametrize(
    ("email", "expected"),
    [("asha.rao@example.com", "a***@example.com"), ("", "***"), (None, "***"), ("nope", "***")],
)
def test_mask_email(email, expected):
    assert mask_email(email) == expected


@pytest.mark.parametrize(
    ("phone", "expected"), [("+91 98765 43210", "******3210"), ("12", "***"), (None, "***")]
)
def test_mask_phone(phone, expected):
    assert mask_phone(phone) == expected


def test_keys_match():
    assert keys_match("secret", "secret")
    assert not keys_match("secret", "Secret")
    assert not keys_match(None, "secret")
    assert not keys_match("secret", "")


def test_verify_internal_key_raises():
    with pytest.raises(UnauthorizedError) as info:
        verify_internal_key("wrong", "right")
    assert info.value.code == "INVALID_INTERNAL_KEY"


def test_parse_user():
    assert parse_user(None, None) is None
    user = parse_user("7", "admin")
    assert user.id == 7
    assert user.is_admin
    assert parse_user("8", None).role == "customer"


@pytest.mark.parametrize("bad", ["abc", "0", "-3"])
def test_parse_user_rejects_malformed(bad):
    with pytest.raises(UnauthorizedError):
        parse_user(bad, None)
