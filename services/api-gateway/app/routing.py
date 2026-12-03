"""The route table: which public path goes to which service, and who may call it.

The gateway forwards the path unchanged (``/api/v1/auth/login`` on the gateway becomes
``/api/v1/auth/login`` on auth-service), so this table only decides the *destination*
and the *policy*.

Adding a service in a later phase = adding rows here + one URL in config.py.
"""

import posixpath
from dataclasses import dataclass
from enum import StrEnum

from insurewise_common.errors import BadRequestError, NotFoundError


class AuthMode(StrEnum):
    PUBLIC = "public"  # no token needed; any token sent is ignored
    OPTIONAL = "optional"  # guests allowed; a valid token adds X-User-Id
    REQUIRED = "required"  # 401 without a valid token
    ADMIN = "admin"  # 401 without a token, 403 unless the token's role is "admin"


@dataclass(frozen=True, slots=True)
class RouteRule:
    prefix: str  # matches the prefix itself and anything below it ("/a" matches "/a/b")
    upstream: str  # key into Settings.upstream_urls()
    auth: AuthMode
    rate_limit: str = "default"  # name of the limiter bucket (see app/rate_limit.py)
    # If set, ``rate_limit`` applies only to these HTTP methods; others use "default".
    # (Uploading a PDF is expensive; reading your history afterwards is not.)
    rate_limit_methods: frozenset[str] | None = None

    def bucket_for(self, method: str) -> str:
        if self.rate_limit_methods is None or method.upper() in self.rate_limit_methods:
            return self.rate_limit
        return "default"


ROUTES: tuple[RouteRule, ...] = (
    # Phase 2
    RouteRule("/api/v1/auth/me", "auth", AuthMode.REQUIRED),
    RouteRule("/api/v1/auth", "auth", AuthMode.PUBLIC, rate_limit="auth"),
    # Phase 3: browsing, comparing and quoting need no account.
    RouteRule("/api/v1/catalogue", "catalogue", AuthMode.PUBLIC),
    # Public lookups of vehicle data: a tighter bucket makes bulk scraping slow.
    RouteRule("/api/v1/vehicles", "vehicles", AuthMode.PUBLIC, rate_limit="lookup"),
    # Phase 4: guests may analyse a PDF; a valid token additionally saves it to history.
    RouteRule("/api/v1/analyzer/rules", "analyzer", AuthMode.PUBLIC),
    RouteRule(
        "/api/v1/analyzer",
        "analyzer",
        AuthMode.OPTIONAL,
        rate_limit="upload",
        rate_limit_methods=frozenset({"POST"}),
    ),
    # Phase 5: anyone can plan; a valid token also saves the plan.
    RouteRule("/api/v1/advisor/assumptions", "advisor", AuthMode.PUBLIC),
    RouteRule("/api/v1/advisor", "advisor", AuthMode.OPTIONAL),
    # Phase 6: buying needs an account. (Webhooks and intent creation live under
    # /internal/ in those services, which the gateway never exposes.)
    RouteRule("/api/v1/orders", "orders", AuthMode.REQUIRED),
    # Own bucket: sharing "auth" would make payments and logins compete for one allowance.
    RouteRule("/api/v1/payments", "payments", AuthMode.REQUIRED, rate_limit="payment"),
    RouteRule("/api/v1/notifications", "notifications", AuthMode.REQUIRED),
    # Admin back office. Services check the role again (defence in depth).
    RouteRule("/api/v1/auth/admin", "auth", AuthMode.ADMIN),
    RouteRule("/api/v1/orders/admin", "orders", AuthMode.ADMIN),
    RouteRule("/api/v1/payments/admin", "payments", AuthMode.ADMIN),
    # Phase 16: claims. Customers need a login; the officer's routes need the admin role.
    RouteRule("/api/v1/claims", "claims", AuthMode.REQUIRED),
    RouteRule("/api/v1/claims/admin", "claims", AuthMode.ADMIN),
    # Phase 17: e-KYC (customer wizard; the review queue needs the admin role).
    RouteRule("/api/v1/kyc", "kyc", AuthMode.REQUIRED),
    RouteRule("/api/v1/kyc/admin", "kyc", AuthMode.ADMIN),
    # Phase 11: smart search. Public; its own bucket because each call may use the LLM.
    RouteRule("/api/v1/search", "search", AuthMode.PUBLIC, rate_limit="ai"),
)

#: Path segments that must never be reachable from outside, whatever the table says.
BLOCKED_SEGMENTS = frozenset({"internal"})


def _validate_path(path: str) -> None:
    """Reject paths that could trick a prefix check (path traversal).

    ``/api/v1/auth/../internal/users/1`` starts with ``/api/v1/auth``, but a server that
    normalises dot-segments would serve ``/api/v1/internal/users/1``, an internal route.
    We refuse anything that is not already in normal form.
    """
    if "\\" in path or posixpath.normpath(path) != path.rstrip("/") or "//" in path:
        raise BadRequestError("Malformed request path.", code="INVALID_PATH")


def match_route(path: str, routes: tuple[RouteRule, ...] = ROUTES) -> RouteRule:
    """Return the most specific rule for ``path`` or raise ``NotFoundError``."""
    _validate_path(path)
    if BLOCKED_SEGMENTS.intersection(path.split("/")):
        raise NotFoundError()  # 404, not 403: don't even confirm the route exists

    candidates = [r for r in routes if path == r.prefix or path.startswith(r.prefix + "/")]
    if not candidates:
        raise NotFoundError()
    # Longest prefix wins, so "/api/v1/auth/me" beats "/api/v1/auth".
    return max(candidates, key=lambda r: len(r.prefix))
