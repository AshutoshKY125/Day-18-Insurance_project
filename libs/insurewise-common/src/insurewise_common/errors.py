"""Domain exceptions and the standard error envelope.

Business code raises these exceptions, for example ``raise NotFoundError("Policy not
found")``, and never builds HTTP responses itself. One handler per framework converts
them into the envelope every client can rely on::

    {"error": {"code": "NOT_FOUND", "message": "Policy not found",
               "details": {}, "request_id": "9f2c..."}}

The frontend branches on ``code``, which is stable and machine-readable. ``message`` is
for humans and may change wording at any time.
"""

from typing import Any


class AppError(Exception):
    """Base class for every expected, client-visible error."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    default_message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        # Subclasses can be narrowed further, e.g. NotFoundError(code="POLICY_NOT_FOUND").
        if code:
            self.code = code
        self.details = details or {}
        # Extra response headers some errors need by HTTP convention:
        # 401 -> WWW-Authenticate, 429/503 -> Retry-After.
        self.headers = headers or {}
        super().__init__(self.message)


class BadRequestError(AppError):
    status_code = 400
    code = "BAD_REQUEST"
    default_message = "The request is invalid."


class UnauthorizedError(AppError):
    """The caller is not authenticated (missing/invalid/expired credentials)."""

    status_code = 401
    code = "UNAUTHORIZED"
    default_message = "Authentication is required."


class ForbiddenError(AppError):
    """The caller is authenticated but not allowed to do this."""

    status_code = 403
    code = "FORBIDDEN"
    default_message = "You are not allowed to perform this action."


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    """The request clashes with current state, e.g. email already registered."""

    status_code = 409
    code = "CONFLICT"
    default_message = "The request conflicts with the current state."


class ValidationFailedError(AppError):
    """Input is well-formed JSON but breaks a business rule."""

    status_code = 422
    code = "VALIDATION_ERROR"
    default_message = "The request failed validation."


class RateLimitedError(AppError):
    status_code = 429
    code = "RATE_LIMITED"
    default_message = "Too many requests. Please slow down."


class DependencyUnavailableError(AppError):
    """Another service or the database did not answer in time."""

    status_code = 503
    code = "DEPENDENCY_UNAVAILABLE"
    default_message = "A required service is temporarily unavailable."


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "PAYLOAD_TOO_LARGE"
    default_message = "The request body is too large."


class BadGatewayError(AppError):
    """A downstream service answered with something unusable (protocol error, reset...)."""

    status_code = 502
    code = "BAD_GATEWAY"
    default_message = "A required service returned an invalid response."


class GatewayTimeoutError(AppError):
    """A downstream service accepted the request but did not answer in time."""

    status_code = 504
    code = "GATEWAY_TIMEOUT"
    default_message = "A required service took too long to respond."


#: Codes for errors raised by the frameworks themselves (unknown route, wrong method...).
STATUS_TO_CODE: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    502: "BAD_GATEWAY",
    503: "DEPENDENCY_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}


def error_body(
    code: str,
    message: str,
    details: dict[str, Any] | list[Any] | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Build the standard error envelope."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details if details is not None else {},
            "request_id": request_id,
        }
    }
