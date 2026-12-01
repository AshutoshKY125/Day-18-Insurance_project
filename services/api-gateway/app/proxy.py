"""Reverse proxy: forward one incoming request to an upstream service and relay the answer.

What a reverse proxy must get right:
* **Header hygiene.** Drop hop-by-hop headers (they describe *this* TCP connection, not
  the message), drop anything a client could use to impersonate the gateway (X-User-Id,
  X-Internal-Key), then add our own trusted headers.
* **Limits.** Refuse oversized bodies before reading them all into memory.
* **Failure mapping.** "Upstream is down" (503) and "upstream is slow" (504) are different
  problems, and clients and operators need to tell them apart.
"""

import logging

import httpx
from fastapi import Request, Response

from app.auth import Identity
from insurewise_common.errors import (
    BadGatewayError,
    DependencyUnavailableError,
    GatewayTimeoutError,
    PayloadTooLargeError,
)
from insurewise_common.headers import (
    INTERNAL_KEY_HEADER,
    REQUEST_ID_HEADER,
    USER_ID_HEADER,
    USER_ROLE_HEADER,
)

logger = logging.getLogger(__name__)

#: RFC 9110 §7.6.1 connection-specific headers, plus framing headers httpx recomputes.
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)

#: Headers only the gateway may set. Any client-supplied copy is removed first.
GATEWAY_OWNED = frozenset(
    {
        INTERNAL_KEY_HEADER.lower(),
        USER_ID_HEADER.lower(),
        USER_ROLE_HEADER.lower(),
        REQUEST_ID_HEADER.lower(),  # re-added below with the sanitised value
        "x-forwarded-for",
        "x-forwarded-proto",
        "x-forwarded-host",
        # Services never need the raw JWT; not forwarding it limits where tokens can leak.
        "authorization",
        "cookie",
    }
)


def build_upstream_headers(
    request: Request, identity: Identity | None, request_id: str
) -> dict[str, str]:
    headers = {
        name: value
        for name, value in request.headers.items()
        if name.lower() not in HOP_BY_HOP and name.lower() not in GATEWAY_OWNED
    }
    headers[REQUEST_ID_HEADER] = request_id
    # The gateway is the edge, so it overwrites (never appends to) X-Forwarded-For:
    # a client could put any IP it likes into its own copy.
    if request.client:
        headers["X-Forwarded-For"] = request.client.host
    headers["X-Forwarded-Proto"] = request.url.scheme
    if "host" in request.headers:
        headers["X-Forwarded-Host"] = request.headers["host"]
    if identity is not None:
        headers[USER_ID_HEADER] = str(identity.user_id)
        headers[USER_ROLE_HEADER] = identity.role
    # X-Internal-Key is added by the httpx client itself (see insurewise_common.http_clients).
    return headers


async def read_body_limited(request: Request, max_bytes: int) -> bytes:
    """Read the request body, refusing it as soon as it exceeds ``max_bytes``."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise PayloadTooLargeError(details={"max_bytes": max_bytes})

    # Content-Length can be absent (chunked upload) or wrong, so count while streaming.
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise PayloadTooLargeError(details={"max_bytes": max_bytes})
        chunks.append(chunk)
    return b"".join(chunks)


def _response_headers(upstream: httpx.Response) -> list[tuple[str, str]]:
    # httpx already decompressed the body, so the upstream's Content-Encoding and
    # Content-Length no longer describe what we send. Starlette recomputes the length.
    skip = HOP_BY_HOP | {"content-encoding", REQUEST_ID_HEADER.lower()}
    return [(k, v) for k, v in upstream.headers.multi_items() if k.lower() not in skip]


async def forward(
    *,
    client: httpx.AsyncClient,
    upstream_name: str,
    request: Request,
    body: bytes,
    identity: Identity | None,
    request_id: str,
) -> Response:
    """Send the request upstream and convert the reply (or the failure) into a response."""
    url = request.url.path
    if request.url.query:
        url = f"{url}?{request.url.query}"

    try:
        upstream = await client.request(
            request.method,
            url,
            content=body or None,
            headers=build_upstream_headers(request, identity, request_id),
        )
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        logger.warning("upstream unavailable", extra={"upstream": upstream_name})
        raise DependencyUnavailableError(
            f"The {upstream_name} service is unavailable. Please try again shortly.",
            code="UPSTREAM_UNAVAILABLE",
            details={"service": upstream_name},
            headers={"Retry-After": "5"},
        ) from exc
    except httpx.TimeoutException as exc:  # read/write/pool timeout after connecting
        logger.warning("upstream timeout", extra={"upstream": upstream_name})
        raise GatewayTimeoutError(details={"service": upstream_name}) from exc
    except httpx.HTTPError as exc:
        logger.exception("upstream protocol error", extra={"upstream": upstream_name})
        raise BadGatewayError(details={"service": upstream_name}) from exc

    response = Response(content=upstream.content, status_code=upstream.status_code)
    for name, value in _response_headers(upstream):
        response.headers.append(name, value)  # append keeps repeated headers (Set-Cookie)
    return response
