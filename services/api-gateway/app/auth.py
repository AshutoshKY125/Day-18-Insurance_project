"""JWT verification at the edge.

The gateway is the only component that looks at access tokens. Services behind it receive
``X-User-Id`` / ``X-User-Role`` instead (see ADR 0007).
"""

from dataclasses import dataclass

import jwt

from app.config import Settings
from insurewise_common.errors import UnauthorizedError

# RFC 6750: a 401 for a bearer-protected resource must say how to authenticate.
_CHALLENGE = {"WWW-Authenticate": 'Bearer realm="insurewise"'}


@dataclass(frozen=True, slots=True)
class Identity:
    user_id: int
    role: str


def _invalid(message: str, code: str = "INVALID_TOKEN") -> UnauthorizedError:
    return UnauthorizedError(
        message,
        code=code,
        headers={
            "WWW-Authenticate": (
                f'Bearer realm="insurewise", error="invalid_token", error_description="{message}"'
            )
        },
    )


def missing_token_error() -> UnauthorizedError:
    return UnauthorizedError(
        "Log in to use this feature.", code="AUTH_REQUIRED", headers=_CHALLENGE
    )


def authenticate(authorization: str | None, settings: Settings) -> Identity | None:
    """Return the caller's identity, ``None`` if no token was sent, or raise on a bad token.

    A *bad* token is always an error, even on optional routes: silently treating it as a
    guest would hide bugs (for example an expired token the frontend forgot to refresh).
    """
    if not authorization:
        return None

    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _invalid("Authorization header must be 'Bearer <token>'.")

    try:
        claims = jwt.decode(
            token.strip(),
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],  # never trust the token's own "alg"
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            leeway=settings.jwt_leeway_seconds,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        # A distinct code tells the frontend: "call /auth/refresh, then retry".
        raise _invalid("Access token expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise _invalid("Access token is invalid.") from exc

    if claims.get("type") != "access":
        raise _invalid("Access token is invalid.")
    try:
        user_id = int(claims["sub"])
    except (TypeError, ValueError) as exc:
        raise _invalid("Access token is invalid.") from exc

    return Identity(user_id=user_id, role=str(claims.get("role", "customer")))
