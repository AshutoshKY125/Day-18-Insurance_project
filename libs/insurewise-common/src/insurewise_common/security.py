"""Service-to-service trust helpers, independent of any web framework.

Inside our network the API gateway has already verified the user's JWT. It forwards the
user's identity in ``X-User-Id``/``X-User-Role`` headers together with the shared
``X-Internal-Key``. A service trusts the identity headers **only** if the internal key
is correct; otherwise anyone who reached the service directly could claim to be any user.

Production systems usually replace the shared key with mutual TLS or signed service
tokens. The shared key teaches the same idea with far less setup.
"""

import hmac
from dataclasses import dataclass

from insurewise_common.errors import UnauthorizedError


@dataclass(frozen=True, slots=True)
class CurrentUser:
    """The authenticated user, as asserted by the API gateway."""

    id: int
    role: str = "customer"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def keys_match(provided: str | None, expected: str) -> bool:
    """Compare secrets in constant time.

    ``==`` stops at the first different character, so an attacker could measure response
    times to guess the key one character at a time (a timing attack).
    ``hmac.compare_digest`` always takes the same time for strings of equal length.
    """
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode(), expected.encode())


def verify_internal_key(provided: str | None, expected: str) -> None:
    """Raise :class:`UnauthorizedError` unless ``provided`` equals ``expected``."""
    if not keys_match(provided, expected):
        raise UnauthorizedError(
            "Missing or invalid internal service key.", code="INVALID_INTERNAL_KEY"
        )


def parse_user(user_id: str | None, role: str | None) -> CurrentUser | None:
    """Turn the gateway's identity headers into a :class:`CurrentUser` (or ``None``)."""
    if not user_id:
        return None
    try:
        uid = int(user_id)
    except ValueError as exc:
        raise UnauthorizedError("Malformed user identity header.") from exc
    if uid <= 0:
        raise UnauthorizedError("Malformed user identity header.")
    return CurrentUser(id=uid, role=role or "customer")
