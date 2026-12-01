"""HTTP header names used between InsureWise components.

Keeping them in one module avoids typos such as ``X-Request-Id`` vs ``X-Request-ID`` in
different services. HTTP header names are case-insensitive on the wire, but our code and
docs should still spell them one way.
"""

#: Correlation ID that follows one user action through every service it touches.
REQUEST_ID_HEADER = "X-Request-ID"

#: Shared secret proving that a call comes from another InsureWise component.
INTERNAL_KEY_HEADER = "X-Internal-Key"

#: Authenticated user's ID, added by the API gateway after it verifies the JWT.
USER_ID_HEADER = "X-User-Id"

#: Authenticated user's role (``customer`` or ``admin``), added by the API gateway.
USER_ROLE_HEADER = "X-User-Role"

#: Client-chosen key that makes a retried POST safe (payments, orders).
IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
