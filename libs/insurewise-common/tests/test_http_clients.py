import asyncio

import httpx

from insurewise_common.context import reset_request_id, set_request_id
from insurewise_common.http_clients import (
    DEFAULT_TIMEOUT,
    _add_request_id,
    build_async_client,
    build_sync_client,
)


def test_sync_client_defaults():
    with build_sync_client("http://payment:8007", "k") as client:
        assert client.headers["X-Internal-Key"] == "k"
        assert client.timeout == DEFAULT_TIMEOUT
        assert str(client.base_url) == "http://payment:8007"


def test_async_client_defaults():
    async def run():
        async with build_async_client("http://auth:8001", "k2") as client:
            assert client.headers["X-Internal-Key"] == "k2"
            assert client.timeout.connect == 2.0

    asyncio.run(run())


def test_request_id_is_propagated():
    request = httpx.Request("GET", "http://x/")
    token = set_request_id("rid-9")
    try:
        _add_request_id(request)
    finally:
        reset_request_id(token)
    assert request.headers["X-Request-ID"] == "rid-9"


def test_request_id_not_added_outside_a_request():
    request = httpx.Request("GET", "http://x/")
    _add_request_id(request)
    assert "X-Request-ID" not in request.headers


def test_existing_request_id_is_kept():
    request = httpx.Request("GET", "http://x/", headers={"X-Request-ID": "mine"})
    token = set_request_id("ctx")
    try:
        _add_request_id(request)
    finally:
        reset_request_id(token)
    assert request.headers["X-Request-ID"] == "mine"
