"""Request-scoped context (currently: the request ID).

A ``ContextVar`` behaves like a global variable whose value is private to the current
request. Async servers run many requests concurrently on one thread, so an ordinary
global would be overwritten by whichever request ran last; ``threading.local`` has the
same problem. Each asyncio task (and each thread) sees its own copy of a ``ContextVar``.
"""

import re
import uuid
from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

# Incoming IDs are attacker-controlled: allow only short, safe characters so a client
# cannot inject newlines or fake JSON into our logs.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def new_request_id() -> str:
    """Return a fresh random request ID (32 hex characters)."""
    return uuid.uuid4().hex


def sanitize_request_id(value: str | None) -> str | None:
    """Return ``value`` if it is a safe request ID, otherwise ``None``."""
    if value and _SAFE_REQUEST_ID.fullmatch(value):
        return value
    return None


def get_request_id() -> str | None:
    """Return the current request's ID, or ``None`` outside a request."""
    return _request_id.get()


def set_request_id(value: str | None):
    """Set the current request ID and return a token that can restore the old value."""
    return _request_id.set(value)


def reset_request_id(token) -> None:
    """Restore the request ID that was active before :func:`set_request_id`."""
    _request_id.reset(token)
