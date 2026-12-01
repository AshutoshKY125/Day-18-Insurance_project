import json

import httpx
import pytest
import respx

from insurewise_common.errors import UnauthorizedError
from insurewise_common.notifications import ENDPOINT, NotificationClient
from insurewise_common.webhooks import sign, verify

SECRET = "webhook-secret-" + "s" * 32
BODY = b'{"id":"evt_1","type":"payment.succeeded"}'


def _code(**kwargs) -> str:
    with pytest.raises(UnauthorizedError) as info:
        verify(**({"body": BODY, "secret": SECRET, "now": 1000} | kwargs))
    return info.value.code


def test_valid_signature_round_trip():
    header = sign(BODY, SECRET, timestamp=1000)
    assert header.startswith("t=1000,v1=")
    verify(BODY, header, SECRET, now=1100)  # no exception


def test_tampered_body_rejected():
    header = sign(BODY, SECRET, timestamp=1000)
    assert (
        _code(body=BODY.replace(b"succeeded", b"failed!!!"), header=header) == "INVALID_SIGNATURE"
    )


def test_wrong_secret_rejected():
    assert _code(header=sign(BODY, "attacker-secret", timestamp=1000)) == "INVALID_SIGNATURE"


def test_replay_outside_window_rejected():
    header = sign(BODY, SECRET, timestamp=1000)
    assert _code(header=header, now=1000 + 301) == "SIGNATURE_EXPIRED"


def test_changing_the_timestamp_breaks_the_signature():
    header = sign(BODY, SECRET, timestamp=1000).replace("t=1000", "t=5000")
    assert _code(header=header, now=5000) == "INVALID_SIGNATURE"


@pytest.mark.parametrize("header", [None, "", "garbage", "t=abc,v1=x", "v1=onlyhash"])
def test_malformed_headers(header):
    assert _code(header=header) == "INVALID_SIGNATURE"


@respx.mock(base_url="http://notify.test")
def test_notification_client_sends_payload(respx_mock):
    route = respx_mock.post(ENDPOINT).mock(return_value=httpx.Response(202, json={}))
    client = NotificationClient("http://notify.test", "key")
    ok = client.send(
        "policy_issued", dedupe_key="policy_issued:o1", to_email="a@b.in", user_id=3, data={"x": 1}
    )
    assert ok
    sent = json.loads(route.calls.last.request.content)
    assert sent["dedupe_key"] == "policy_issued:o1"
    assert sent["to"]["email"] == "a@b.in"
    assert route.calls.last.request.headers["X-Internal-Key"] == "key"


@respx.mock(base_url="http://notify.test")
def test_notification_failures_never_raise(respx_mock):
    respx_mock.post(ENDPOINT).mock(side_effect=httpx.ConnectError("down"))
    client = NotificationClient("http://notify.test", "key")
    assert client.send("welcome", dedupe_key="k", to_email="a@b.in") is False
    assert client.send("welcome", dedupe_key="k", to_email=None) is False
    client.close()
