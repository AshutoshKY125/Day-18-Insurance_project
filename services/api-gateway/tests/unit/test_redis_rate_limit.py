"""The Redis-backed limiter, tested against fakeredis (which runs the real Lua script).

No Redis server is needed. Each test runs its coroutine with ``asyncio.run`` and creates the
fake client inside it, because an async Redis client belongs to the event loop that made it.
"""

import asyncio

import fakeredis
import httpx
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.config import Settings
from app.main import build_limiters, create_app
from app.rate_limit import RedisTokenBucketLimiter
from insurewise_common.circuit_breaker import CircuitBreaker


def _breaker() -> CircuitBreaker:
    return CircuitBreaker(failure_threshold=3, reset_timeout_seconds=60)


def test_enforces_capacity_and_reports_retry_after():
    async def scenario():
        redis = fakeredis.FakeAsyncRedis()
        limiter = RedisTokenBucketLimiter(redis, capacity=3, breaker=_breaker())
        decisions = [await limiter.acquire("auth:1.2.3.4") for _ in range(4)]
        await redis.aclose()
        return decisions

    decisions = asyncio.run(scenario())
    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert [d.remaining for d in decisions[:3]] == [2, 1, 0]
    assert decisions[3].retry_after_seconds >= 1


def test_two_gateway_replicas_share_one_count():
    """The reason Redis exists here: N replicas must not allow N times the limit."""

    async def scenario():
        server = fakeredis.FakeServer()  # one Redis, two clients = two gateway processes
        a = fakeredis.FakeAsyncRedis(server=server)
        b = fakeredis.FakeAsyncRedis(server=server)
        replica_a = RedisTokenBucketLimiter(a, capacity=2, breaker=_breaker())
        replica_b = RedisTokenBucketLimiter(b, capacity=2, breaker=_breaker())
        results = [
            (await replica_a.acquire("ip")).allowed,
            (await replica_b.acquire("ip")).allowed,
            (await replica_a.acquire("ip")).allowed,  # third request overall: refused
        ]
        await a.aclose()
        await b.aclose()
        return results

    assert asyncio.run(scenario()) == [True, True, False]


def test_keys_are_independent_and_expire():
    async def scenario():
        redis = fakeredis.FakeAsyncRedis()
        limiter = RedisTokenBucketLimiter(redis, capacity=1, breaker=_breaker())
        first = (await limiter.acquire("a")).allowed
        second = (await limiter.acquire("a")).allowed
        other = (await limiter.acquire("b")).allowed
        ttl = await redis.pttl("insurewise:ratelimit:a")
        await redis.aclose()
        return first, second, other, ttl

    first, second, other, ttl = asyncio.run(scenario())
    assert (first, second, other) == (True, False, True)
    assert 0 < ttl <= 61_000  # idle buckets clean themselves up


class _BrokenRedis:
    """Stands in for an unreachable Redis: every script call fails like a dead socket."""

    def __init__(self) -> None:
        self.calls = 0

    def register_script(self, _source: str):
        async def run(**_kwargs):
            self.calls += 1
            raise RedisConnectionError("connection refused")

        return run


def test_falls_back_to_a_local_bucket_when_redis_is_down():
    redis = _BrokenRedis()
    limiter = RedisTokenBucketLimiter(redis, capacity=2, breaker=_breaker())

    async def scenario():
        return [(await limiter.acquire("ip")).allowed for _ in range(3)]

    # Still limited (by the in-process fallback), and no exception reaches the client.
    assert asyncio.run(scenario()) == [True, True, False]


def test_breaker_stops_calling_a_dead_redis():
    redis = _BrokenRedis()
    breaker = _breaker()
    limiter = RedisTokenBucketLimiter(redis, capacity=100, breaker=breaker)

    async def scenario():
        for _ in range(10):
            await limiter.acquire("ip")

    asyncio.run(scenario())
    assert redis.calls == 3  # after 3 failures the breaker opens: no timeout per request
    assert breaker.state == "open"


def test_all_buckets_share_one_breaker():
    limiters = build_limiters(Settings(), _BrokenRedis())
    breakers = {id(limiter._breaker) for limiter in limiters.values()}
    assert len(breakers) == 1


def test_gateway_uses_redis_when_given_a_client(auth_upstream):
    """End to end through the app: the login bucket is counted in (fake) Redis."""
    redis = fakeredis.FakeAsyncRedis()
    app = create_app(Settings(rate_limit_auth_per_minute=2), redis_client=redis)
    auth_upstream.post("/api/v1/auth/login").mock(return_value=httpx.Response(200, json={}))
    with TestClient(app, raise_server_exceptions=False) as client:
        statuses = [client.post("/api/v1/auth/login", json={}).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]
    assert isinstance(app.state.limiters["auth"], RedisTokenBucketLimiter)
