"""Application factory for the API gateway.

Request pipeline (outermost first):

    CORS -> security headers -> request ID + access log -> catch-all proxy route
                                                            |- match route (404 / 400)
                                                            |- rate limit (429)
                                                            |- authenticate (401)
                                                            |- read body (413)
                                                            '- forward (503 / 504 / 502)
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.audit import ACCESS_REASON_HEADER, AdminAccessLog
from app.auth import authenticate, missing_token_error
from app.config import Settings, get_settings
from app.proxy import forward, read_body_limited
from app.rate_limit import RedisTokenBucketLimiter, TokenBucketLimiter
from app.routing import AuthMode, match_route
from app.security_headers import SecurityHeadersMiddleware
from insurewise_common.circuit_breaker import CircuitBreaker
from insurewise_common.errors import ForbiddenError, RateLimitedError
from insurewise_common.fastapi_support import build_health_router, install_common
from insurewise_common.http_clients import build_async_client
from insurewise_common.logging_setup import configure_logging

PROXY_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


def _client_key(request: Request) -> str:
    # Direct peer address. Behind a load balancer you would read X-Forwarded-For, but
    # only from a trusted proxy (anyone can send that header).
    return request.client.host if request.client else "unknown"


def build_limiters(settings: Settings, redis_client: Any | None) -> dict[str, Any]:
    """One limiter per named bucket (see routing.py). With a Redis client the counters are
    shared by every gateway replica; all buckets share ONE breaker because they share one
    Redis: if it is down for one bucket, it is down for all."""
    per_minute = {
        "default": settings.rate_limit_default_per_minute,
        "auth": settings.rate_limit_auth_per_minute,
        "lookup": settings.rate_limit_lookup_per_minute,
        "upload": settings.rate_limit_upload_per_minute,
        "ai": settings.rate_limit_ai_per_minute,
        "payment": settings.rate_limit_payment_per_minute,
    }
    if redis_client is None:
        return {name: TokenBucketLimiter(limit) for name, limit in per_minute.items()}
    breaker = CircuitBreaker(failure_threshold=3, reset_timeout_seconds=15)
    return {
        name: RedisTokenBucketLimiter(redis_client, limit, breaker=breaker)
        for name, limit in per_minute.items()
    }


def create_app(settings: Settings | None = None, *, redis_client: Any | None = None) -> FastAPI:
    """``redis_client`` lets tests inject a fake Redis; otherwise REDIS_URL decides."""
    settings = settings or get_settings()
    configure_logging(settings.service_name, settings.log_level)
    if redis_client is None and settings.redis_url:
        # from_url does not connect yet: the first rate-limit check opens the connection.
        redis_client = aioredis.Redis.from_url(
            settings.redis_url,
            socket_timeout=settings.redis_timeout_seconds,
            socket_connect_timeout=settings.redis_timeout_seconds,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Create one pooled HTTP client per upstream at start-up and close them at shutdown.

        Reusing clients keeps TCP connections open between requests (keep-alive), which
        saves a connection handshake on every proxied call.
        """
        internal_key = settings.internal_api_key.get_secret_value()
        app.state.upstreams = {
            name: build_async_client(
                url,
                internal_key,
                timeout=httpx.Timeout(settings.upstream_timeout(name), connect=2.0),
            )
            for name, url in settings.upstream_urls().items()
        }
        try:
            yield
        finally:
            for client in app.state.upstreams.values():
                await client.aclose()
            if redis_client is not None:
                await redis_client.aclose()

    app = FastAPI(
        title="InsureWise API gateway",
        version="1.0.0",
        description="Single public entry point. Routes /api/v1/* to the owning service.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.limiters = build_limiters(settings, redis_client)
    app.state.admin_log = AdminAccessLog(settings.admin_audit_path)

    install_common(app)
    app.add_middleware(SecurityHeadersMiddleware)
    # Added last = outermost, so even error responses carry CORS headers and the browser
    # can show the real error instead of a confusing "CORS failed".
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # we use Authorization headers, not cookies
        allow_methods=[*PROXY_METHODS, "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "Idempotency-Key",
            ACCESS_REASON_HEADER,  # why an admin opens personal data (audit log)
        ],
        # Content-Disposition: lets the browser read the file name of PDF downloads.
        expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
        max_age=600,  # browsers may cache the preflight answer for 10 minutes
    )

    app.include_router(build_health_router(settings.service_name))

    def require_admin(request: Request) -> Any:
        identity = authenticate(request.headers.get("authorization"), settings)
        if identity is None:
            raise missing_token_error()
        if identity.role != "admin":
            raise ForbiddenError("Administrators only.", code="ADMIN_ONLY")
        return identity

    def audit(request: Request, identity: Any, status: int) -> None:
        app.state.admin_log.record(
            admin_id=identity.user_id,
            method=request.method,
            path=request.url.path,
            query=request.url.query,
            status=status,
            reason=request.headers.get(ACCESS_REASON_HEADER),
            request_id=request.state.request_id,
        )

    @app.get("/api/v1/admin/access-log", tags=["admin"], summary="Admin access log (newest first)")
    async def access_log(
        request: Request, limit: int = Query(default=100, ge=1, le=500)
    ) -> dict[str, Any]:
        identity = require_admin(request)
        audit(request, identity, 200)  # reading the log is itself an admin access
        return {"items": app.state.admin_log.tail(limit)}

    @app.api_route("/api/{path:path}", methods=PROXY_METHODS, include_in_schema=False)
    async def proxy(request: Request) -> Response:
        rule = match_route(request.url.path)

        bucket = rule.bucket_for(request.method)
        decision = await app.state.limiters[bucket].acquire(f"{bucket}:{_client_key(request)}")
        if not decision.allowed:
            raise RateLimitedError(headers={"Retry-After": str(decision.retry_after_seconds)})

        identity = None
        if rule.auth is not AuthMode.PUBLIC:
            identity = authenticate(request.headers.get("authorization"), settings)
            if identity is None and rule.auth in (AuthMode.REQUIRED, AuthMode.ADMIN):
                raise missing_token_error()
            if rule.auth is AuthMode.ADMIN and identity is not None and identity.role != "admin":
                raise ForbiddenError("Administrators only.", code="ADMIN_ONLY")

        body = await read_body_limited(request, settings.max_body_bytes)
        try:
            response = await forward(
                client=app.state.upstreams[rule.upstream],
                upstream_name=rule.upstream,
                request=request,
                body=body,
                identity=identity,
                request_id=request.state.request_id,
            )
        except Exception as exc:
            if rule.auth is AuthMode.ADMIN and identity is not None:
                audit(request, identity, getattr(exc, "status_code", 500))
            raise
        if rule.auth is AuthMode.ADMIN and identity is not None:
            audit(request, identity, response.status_code)  # every admin request, any outcome
        return response

    return app


app = create_app()
