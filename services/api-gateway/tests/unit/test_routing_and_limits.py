import pytest

from app.rate_limit import TokenBucketLimiter
from app.routing import AuthMode, RouteRule, match_route
from insurewise_common.errors import BadRequestError, NotFoundError


@pytest.mark.parametrize(
    ("path", "upstream", "auth"),
    [
        ("/api/v1/auth/login", "auth", AuthMode.PUBLIC),
        ("/api/v1/auth", "auth", AuthMode.PUBLIC),
        ("/api/v1/auth/me", "auth", AuthMode.REQUIRED),  # longest prefix wins
        ("/api/v1/auth/me/sessions", "auth", AuthMode.REQUIRED),
    ],
)
def test_match_route(path, upstream, auth):
    rule = match_route(path)
    assert (rule.upstream, rule.auth) == (upstream, auth)


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/authx/login",  # prefix must end at a segment boundary
        "/api/v1/unknown",
        "/api/v1/internal/users/1",  # internal routes are never public
        "/api/v1/auth/internal/x",
    ],
)
def test_unmatched_or_blocked_paths_are_404(path):
    with pytest.raises(NotFoundError):
        match_route(path)


@pytest.mark.parametrize(
    "path",
    ["/api/v1/auth/../internal/users/1", "/api/v1/auth/./login", "/api/v1//auth", "/api\\v1"],
)
def test_traversal_and_malformed_paths_rejected(path):
    with pytest.raises(BadRequestError):
        match_route(path)


def test_every_route_bucket_has_a_limiter():
    """A typo in a route's bucket name would crash requests with KeyError at runtime."""
    from app.main import create_app
    from app.routing import ROUTES

    limiters = create_app().state.limiters
    assert {r.rate_limit for r in ROUTES} <= set(limiters)


def test_custom_route_table():
    routes = (RouteRule("/api/v1/x", "x", AuthMode.OPTIONAL),)
    assert match_route("/api/v1/x/1", routes).auth is AuthMode.OPTIONAL


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_token_bucket_allows_burst_then_blocks_then_refills():
    clock = FakeClock()
    limiter = TokenBucketLimiter(capacity=3, period_seconds=60, clock=clock)
    assert [limiter.check("ip").allowed for _ in range(3)] == [True, True, True]

    blocked = limiter.check("ip")
    assert not blocked.allowed
    assert blocked.retry_after_seconds == 20  # 1 token per 20 s

    clock.now += 20
    assert limiter.check("ip").allowed
    assert not limiter.check("ip").allowed


def test_token_bucket_keys_are_independent():
    limiter = TokenBucketLimiter(capacity=1, clock=FakeClock())
    assert limiter.check("a").allowed
    assert not limiter.check("a").allowed
    assert limiter.check("b").allowed


def test_token_bucket_memory_is_bounded():
    clock = FakeClock()
    limiter = TokenBucketLimiter(capacity=2, period_seconds=60, clock=clock, max_keys=3)
    for key in "abc":
        limiter.check(key)
    clock.now += 1  # buckets are not full yet, so the oldest one gets evicted
    limiter.check("d")
    assert len(limiter._buckets) == 3
    assert "a" not in limiter._buckets

    clock.now += 120  # everything idle long enough to be full again: all evicted
    limiter.check("e")
    assert set(limiter._buckets) == {"e"}
