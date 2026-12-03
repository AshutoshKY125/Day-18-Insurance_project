"""FastAPI glue: request-ID middleware, error handlers, auth dependencies, health router.

Usage in a service's ``create_app()``::

    configure_logging("auth-service", settings.log_level)   # from logging_setup
    app = FastAPI(...)
    install_common(app)
    app.include_router(build_health_router("auth-service", {"database": sqlalchemy_check(engine)}))
"""

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Security
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from insurewise_common.context import (
    get_request_id,
    new_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)
from insurewise_common.errors import (
    STATUS_TO_CODE,
    AppError,
    BadRequestError,
    ForbiddenError,
    UnauthorizedError,
    error_body,
)
from insurewise_common.headers import (
    INTERNAL_KEY_HEADER,
    REQUEST_ID_HEADER,
    USER_ID_HEADER,
    USER_ROLE_HEADER,
)

__all__ = [
    "RequestContextMiddleware",
    "build_health_router",
    "current_user_dependency",
    "install_common",
    "internal_key_guard",
    "internal_key_scheme",
    "register_exception_handlers",
    "user_id_scheme",
]
from insurewise_common.health import ReadinessCheck, run_checks
from insurewise_common.security import CurrentUser, parse_user, verify_internal_key

access_logger = logging.getLogger("insurewise.access")
error_logger = logging.getLogger("insurewise.error")


# --------------------------------------------------------------------------- middleware
class RequestContextMiddleware:
    """Pure ASGI middleware that gives every request an ID and writes one access log line.

    It reuses a safe incoming ``X-Request-ID`` (set by the gateway or the browser) or creates
    one, stores it in the context var (for logs) and in ``scope["state"]`` (for exception
    handlers), and echoes it in the response header so a user can quote it to support.

    Pure ASGI is used instead of Starlette's ``BaseHTTPMiddleware`` because it is faster,
    works with streaming responses, and runs the endpoint in the same task (so context
    behaves predictably in both directions).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # e.g. "lifespan" startup/shutdown events
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = sanitize_request_id(incoming) or new_request_id()
        scope.setdefault("state", {})["request_id"] = request_id
        token = set_request_id(request_id)
        started = time.perf_counter()
        status_code = 500  # assume failure until the response actually starts

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            access_logger.info(
                "request completed",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            reset_request_id(token)


# ------------------------------------------------------------------------ error handlers
def _request_id_of(request: Request) -> str | None:
    return getattr(request.state, "request_id", None) or get_request_id()


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id = _request_id_of(request)
    response_headers = dict(headers or {})
    if request_id:
        response_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status_code,
        content=error_body(code, message, details, request_id),
        headers=response_headers,
    )


def _clean_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only where/what/why. Dropping ``input`` avoids echoing secrets such as passwords."""
    return [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in errors]


def register_exception_handlers(app: FastAPI) -> None:
    """Make every error, expected or not, leave the service in the standard envelope."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            request, exc.status_code, exc.code, exc.message, exc.details, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = jsonable_encoder(_clean_validation_errors(list(exc.errors())))
        return _error_response(
            request, 422, "VALIDATION_ERROR", "The request failed validation.", {"fields": fields}
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = STATUS_TO_CODE.get(exc.status_code, "HTTP_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else code.replace("_", " ").capitalize()
        return _error_response(request, exc.status_code, code, message, headers=exc.headers)

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Log the full traceback for developers, but never leak it to the client.
        error_logger.exception("unhandled error", extra={"request_id": _request_id_of(request)})
        return _error_response(request, 500, "INTERNAL_ERROR", "An unexpected error occurred.")


def install_common(app: FastAPI) -> None:
    """Attach the request-ID middleware and the standard exception handlers."""
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)


# ------------------------------------------------------------------------- dependencies
KeyProvider = Callable[[], str]

# Declaring the headers as OpenAPI *security schemes* (not ordinary parameters) gives each
# service's Swagger page (/docs) an "Authorize" button where a developer can paste the
# internal key and a user id once, then try every endpoint. auto_error=False: we raise our
# own UnauthorizedError so the response uses the standard error envelope.
internal_key_scheme = APIKeyHeader(
    name=INTERNAL_KEY_HEADER,
    scheme_name="InternalKey",
    description="Shared service key (INTERNAL_API_KEY in the repo-root .env).",
    auto_error=False,
)
user_id_scheme = APIKeyHeader(
    name=USER_ID_HEADER,
    scheme_name="UserId",
    description="User id the gateway puts here after verifying a JWT. Needs InternalKey too.",
    auto_error=False,
)


def internal_key_guard(get_expected_key: KeyProvider) -> Callable[..., None]:
    """Build a dependency that rejects requests without the right ``X-Internal-Key``.

    The key is read through a function (not a fixed string) so tests and settings reloads
    see the current value.
    """

    def guard(provided: str | None = Security(internal_key_scheme)) -> None:
        verify_internal_key(provided, get_expected_key())

    return guard


def current_user_dependency(
    get_expected_key: KeyProvider, *, required: bool = True
) -> Callable[..., CurrentUser | None]:
    """Build a dependency returning the gateway-asserted user.

    ``required=False`` suits endpoints that work for guests but do more for logged-in
    users, such as saving the analysis history.
    """

    def dependency(
        request: Request,
        user_id: str | None = Security(user_id_scheme),
        internal_key: str | None = Security(internal_key_scheme),
    ) -> CurrentUser | None:
        user = parse_user(user_id, request.headers.get(USER_ROLE_HEADER))
        if user is None:
            if required:
                raise UnauthorizedError()
            return None
        verify_internal_key(internal_key, get_expected_key())
        return user

    return dependency


def admin_user_dependency(get_expected_key: KeyProvider) -> Callable[..., CurrentUser]:
    """Like ``current_user_dependency`` but 403 unless the gateway-asserted role is admin.

    The gateway already blocks non-admins on ``/admin`` routes; checking again here means a
    misconfigured route table can never expose back-office data (defence in depth).
    """
    require_user = current_user_dependency(get_expected_key)

    def dependency(user: CurrentUser = Depends(require_user)) -> CurrentUser:
        if not user.is_admin:
            raise ForbiddenError("Administrators only.", code="ADMIN_ONLY")
        return user

    return dependency


#: An admin must say why they open personal data; the gateway writes it to the access log.
ACCESS_REASON_HEADER = "X-Access-Reason"
MIN_ACCESS_REASON = 10


def access_reason(
    reason: str | None = Header(default=None, alias=ACCESS_REASON_HEADER),
) -> str:
    """Dependency for "reveal personal data" routes: a written reason is required (400)."""
    text = (reason or "").strip()
    if len(text) < MIN_ACCESS_REASON:
        raise BadRequestError(
            f"Give a reason of at least {MIN_ACCESS_REASON} characters to view personal data.",
            code="ACCESS_REASON_REQUIRED",
        )
    return text[:200]


def forbid_self_decision(subject_user_id: int, officer: CurrentUser) -> None:
    """Guardrail: nobody decides their own claim or KYC (conflict of interest)."""
    if subject_user_id == officer.id:
        raise ForbiddenError(
            "You cannot decide on your own case. Ask another administrator.",
            code="SELF_DECISION_FORBIDDEN",
        )


# -------------------------------------------------------------------------------- health
def build_health_router(
    service_name: str, checks: Mapping[str, ReadinessCheck] | None = None
) -> APIRouter:
    """``GET /health`` (liveness) and ``GET /ready`` (readiness). See ``health.py``."""
    router = APIRouter(tags=["health"])
    readiness_checks = dict(checks or {})

    @router.get("/health", summary="Liveness probe")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    @router.get("/ready", summary="Readiness probe")
    async def ready() -> JSONResponse:
        # Checks are blocking (sync DB drivers), so run them in a worker thread instead of
        # freezing the event loop that serves every other request.
        ok, results = await run_in_threadpool(run_checks, readiness_checks)
        return JSONResponse(
            status_code=200 if ok else 503,
            content={
                "status": "ready" if ok else "not_ready",
                "service": service_name,
                "checks": results,
            },
        )

    return router
