"""Signed webhooks: prove a callback really came from our payment service, untampered.

The receiver gets a POST from "somewhere". Anyone who learns the URL could post a fake
``payment.succeeded`` event and get a policy for free. So the sender signs the exact
bytes of the body with a shared secret (HMAC-SHA256), and the receiver recomputes and
compares. This is the same scheme Stripe and Razorpay use:

    X-Signature: t=1733050000,v1=5f2a...   (t = unix timestamp, v1 = hex HMAC)
    signed message = f"{t}.{raw body}"

Including the timestamp in the signed message stops **replay attacks**: an attacker who
captured a genuine webhook cannot resend it hours later, because the old timestamp falls
outside the tolerance window, and changing it breaks the signature.
"""

import hashlib
import hmac
import time

from insurewise_common.errors import UnauthorizedError

SIGNATURE_HEADER = "X-Signature"
DEFAULT_TOLERANCE_SECONDS = 300


def _digest(secret: str, timestamp: int, body: bytes) -> str:
    message = f"{timestamp}.".encode() + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def sign(body: bytes, secret: str, *, timestamp: int | None = None) -> str:
    """Return the ``X-Signature`` header value for ``body``."""
    ts = int(time.time()) if timestamp is None else timestamp
    return f"t={ts},v1={_digest(secret, ts, body)}"


def verify(
    body: bytes,
    header: str | None,
    secret: str,
    *,
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS,
    now: int | None = None,
) -> None:
    """Raise ``UnauthorizedError`` unless ``header`` is a fresh, valid signature of ``body``.

    ``body`` must be the RAW request bytes: re-serialising parsed JSON can change spacing or
    key order, and then the signature would not match.
    """
    if not header:
        raise UnauthorizedError("Missing webhook signature.", code="INVALID_SIGNATURE")
    try:
        parts = dict(item.split("=", 1) for item in header.split(","))
        timestamp = int(parts["t"])
        received = parts["v1"]
    except (ValueError, KeyError) as exc:
        raise UnauthorizedError("Malformed webhook signature.", code="INVALID_SIGNATURE") from exc

    current = int(time.time()) if now is None else now
    if abs(current - timestamp) > tolerance_seconds:
        raise UnauthorizedError("Webhook signature expired.", code="SIGNATURE_EXPIRED")
    # Constant-time comparison: see security.keys_match for why == is not safe here.
    if not hmac.compare_digest(received, _digest(secret, timestamp, body)):
        raise UnauthorizedError("Webhook signature mismatch.", code="INVALID_SIGNATURE")
