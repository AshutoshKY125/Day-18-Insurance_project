"""Flask glue: the same behaviour as ``fastapi_support``, written the Flask way.

Flask has no dependency injection or ASGI middleware. It offers request hooks instead:
``before_request``, ``after_request`` and ``teardown_request``, plus ``errorhandler`` and
decorators. Comparing this file with ``fastapi_support.py`` is a good way to learn both
frameworks.
"""

import functools
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from flask import Blueprint, Flask, Response, g, jsonify, request
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException

from insurewise_common.context import (
    get_request_id,
    new_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)
from insurewise_common.errors import STATUS_TO_CODE, AppError, UnauthorizedError, error_body
from insurewise_common.headers import (
    INTERNAL_KEY_HEADER,
    REQUEST_ID_HEADER,
    USER_ID_HEADER,
    USER_ROLE_HEADER,
)
from insurewise_common.health import ReadinessCheck, run_checks
from insurewise_common.security import CurrentUser, parse_user, verify_internal_key

access_logger = logging.getLogger("insurewise.access")
error_logger = logging.getLogger("insurewise.error")

KeyProvider = Callable[[], str]


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: Mapping[str, str] | None = None,
):
    # Flask accepts a (body, status, headers) tuple as a response.
    return (
        jsonify(error_body(code, message, details, get_request_id())),
        status_code,
        dict(headers or {}),
    )


def install_common(app: Flask) -> None:
    """Register request-ID hooks, the access log and the standard error handlers."""

    @app.before_request
    def start_request_context() -> None:
        incoming = request.headers.get(REQUEST_ID_HEADER)
        g.request_id = sanitize_request_id(incoming) or new_request_id()
        g.request_started = time.perf_counter()
        g.request_id_token = set_request_id(g.request_id)

    @app.after_request
    def finish_request(response: Response) -> Response:
        request_id = g.get("request_id")
        if request_id:
            response.headers[REQUEST_ID_HEADER] = request_id
        started = g.get("request_started")
        access_logger.info(
            "request completed",
            extra={
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2)
                if started
                else None,
            },
        )
        return response

    @app.teardown_request
    def clear_request_context(_exc: BaseException | None) -> None:
        token = g.pop("request_id_token", None)
        if token is not None:
            reset_request_id(token)

    @app.errorhandler(AppError)
    def handle_app_error(exc: AppError):
        return _error_response(exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.errorhandler(ValidationError)
    def handle_validation_error(exc: ValidationError):
        fields = exc.errors(include_url=False, include_context=False, include_input=False)
        return _error_response(
            422, "VALIDATION_ERROR", "The request failed validation.", {"fields": fields}
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        status = exc.code or 500
        code = STATUS_TO_CODE.get(status, "HTTP_ERROR")
        return _error_response(status, code, exc.description or code)

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        error_logger.exception("unhandled error")
        return _error_response(500, "INTERNAL_ERROR", "An unexpected error occurred.")


def require_internal_key(get_expected_key: KeyProvider):
    """Decorator for views that only other InsureWise services may call."""

    def decorator(view):
        @functools.wraps(view)  # keeps the view's name, which Flask uses as the endpoint id
        def wrapper(*args, **kwargs):
            verify_internal_key(request.headers.get(INTERNAL_KEY_HEADER), get_expected_key())
            return view(*args, **kwargs)

        return wrapper

    return decorator


def get_current_user(get_expected_key: KeyProvider, *, required: bool = True) -> CurrentUser | None:
    """Return the gateway-asserted user for the current request (see ``security.py``)."""
    user = parse_user(request.headers.get(USER_ID_HEADER), request.headers.get(USER_ROLE_HEADER))
    if user is None:
        if required:
            raise UnauthorizedError()
        return None
    verify_internal_key(request.headers.get(INTERNAL_KEY_HEADER), get_expected_key())
    return user


def build_health_blueprint(
    service_name: str, checks: Mapping[str, ReadinessCheck] | None = None
) -> Blueprint:
    """``GET /health`` and ``GET /ready``, identical in shape to the FastAPI version."""
    bp = Blueprint("health", __name__)
    readiness_checks = dict(checks or {})

    @bp.get("/health")
    def health():
        return {"status": "ok", "service": service_name}

    @bp.get("/ready")
    def ready():
        ok, results = run_checks(readiness_checks)
        body = {
            "status": "ready" if ok else "not_ready",
            "service": service_name,
            "checks": results,
        }
        return body, 200 if ok else 503

    return bp
