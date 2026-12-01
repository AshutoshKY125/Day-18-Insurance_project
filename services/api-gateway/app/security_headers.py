"""Security headers added to every gateway response.

The gateway is the only thing a browser talks to, so one middleware here protects every
service behind it.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SECURITY_HEADERS = {
    # Never guess a different content type than the one we declare (stops MIME sniffing).
    "X-Content-Type-Options": "nosniff",
    # Our JSON must never be rendered inside someone else's page (clickjacking).
    "X-Frame-Options": "DENY",
    # A JSON API loads nothing: forbid everything if a response is ever opened as a page.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
}

# Responses carrying tokens or personal data must not be stored by browsers or proxies.
# Upstreams may override this (e.g. a cacheable product catalogue).
DEFAULT_CACHE_CONTROL = "no-store"


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if "cache-control" not in headers:
                    headers["Cache-Control"] = DEFAULT_CACHE_CONTROL
            await send(message)

        await self.app(scope, receive, send_with_headers)
