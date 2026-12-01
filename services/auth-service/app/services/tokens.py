"""Access tokens (JWT) and refresh tokens (random opaque strings).

Two kinds of token, on purpose:

* **Access token**: a signed JWT, valid 15 minutes. The gateway verifies it with the shared
  secret and needs no database lookup, so it is fast. It cannot be revoked early, which is
  why it is short-lived.
* **Refresh token**: 64 random characters, valid 7 days, stored (hashed) in our database.
  Because we store it, we CAN revoke it (logout, theft). It is used only to obtain new
  access tokens.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import jwt

from app.config import Settings
from insurewise_common.db import utcnow


@dataclass(frozen=True, slots=True)
class IssuedAccessToken:
    token: str
    expires_in: int  # seconds


def create_access_token(
    *, user_id: int, role: str, settings: Settings, now: datetime | None = None
) -> IssuedAccessToken:
    """Create a signed JWT. The claims are the token contract shared with the gateway."""
    issued_at = now or utcnow()
    lifetime = timedelta(minutes=settings.access_token_ttl_minutes)
    claims = {
        "sub": str(user_id),  # subject: who the token is about (a string by the JWT spec)
        "role": role,
        "type": "access",  # stops a different kind of token being used as an access token
        "iss": settings.jwt_issuer,  # issuer: who created it
        "aud": settings.jwt_audience,  # audience: who it is meant for
        "iat": issued_at,  # issued at
        "exp": issued_at + lifetime,  # expiry: verifiers reject it after this
        "jti": uuid.uuid4().hex,  # unique token id, useful for audit logs
    }
    token = jwt.encode(
        claims, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm
    )
    return IssuedAccessToken(token=token, expires_in=int(lifetime.total_seconds()))


def decode_access_token(token: str, settings: Settings) -> dict:
    """Verify signature, expiry, issuer and audience. Raises ``jwt.InvalidTokenError``.

    auth-service rarely needs this (the gateway does the checking), but tests use it to
    prove the token contract.
    """
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        # Always pin the algorithm list. Accepting whatever the token's header claims is
        # the classic "alg=none" vulnerability.
        algorithms=[settings.jwt_algorithm],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
        options={"require": ["exp", "iat", "sub", "iss", "aud"]},
    )
    if claims.get("type") != "access":
        raise jwt.InvalidTokenError("not an access token")
    return claims


def new_refresh_token() -> str:
    """64 URL-safe characters from the OS cryptographic random generator (384 bits)."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw: str) -> str:
    """SHA-256 hex digest of a refresh token.

    A fast hash is fine HERE (unlike passwords): the token has 384 bits of randomness, so
    guessing it is impossible however fast the hash is. Slow hashing only helps against
    low-entropy secrets that humans choose.
    """
    return hashlib.sha256(raw.encode()).hexdigest()
