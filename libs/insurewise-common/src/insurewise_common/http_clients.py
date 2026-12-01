"""Pre-configured HTTP clients for calling other InsureWise services.

Every client built here:

* has a **timeout**. Without one, a hung downstream service would hold our worker forever
  and the failure would spread upstream (a cascading failure);
* **retries connection failures** (service restarting, port not open yet). Only failures
  where the request never reached the server are retried, so a POST is never sent twice;
* sends ``X-Internal-Key`` so the receiver knows the call is internal;
* forwards the current ``X-Request-ID`` so logs from every service can be joined.
"""

import httpx

from insurewise_common.context import get_request_id
from insurewise_common.headers import INTERNAL_KEY_HEADER, REQUEST_ID_HEADER

#: 5 s overall, but give up connecting after 2 s: a dead host should fail fast.
DEFAULT_TIMEOUT = httpx.Timeout(5.0, connect=2.0)
DEFAULT_CONNECT_RETRIES = 2


def _base_headers(internal_key: str) -> dict[str, str]:
    return {INTERNAL_KEY_HEADER: internal_key, "Accept": "application/json"}


def _add_request_id(request: httpx.Request) -> None:
    request_id = get_request_id()
    if request_id and REQUEST_ID_HEADER not in request.headers:
        request.headers[REQUEST_ID_HEADER] = request_id


async def _add_request_id_async(request: httpx.Request) -> None:
    _add_request_id(request)


def build_async_client(
    base_url: str,
    internal_key: str,
    *,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_CONNECT_RETRIES,
) -> httpx.AsyncClient:
    """Client for FastAPI (async) services. Create once, reuse, close on shutdown."""
    return httpx.AsyncClient(
        base_url=base_url,
        headers=_base_headers(internal_key),
        timeout=timeout,
        transport=httpx.AsyncHTTPTransport(retries=retries),
        event_hooks={"request": [_add_request_id_async]},
    )


def build_sync_client(
    base_url: str,
    internal_key: str,
    *,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_CONNECT_RETRIES,
) -> httpx.Client:
    """Client for Flask (sync) services."""
    return httpx.Client(
        base_url=base_url,
        headers=_base_headers(internal_key),
        timeout=timeout,
        transport=httpx.HTTPTransport(retries=retries),
        event_hooks={"request": [_add_request_id]},
    )
