"""Token-bucket rate limiting, in memory (local runs) or in Redis (Docker).

Token bucket: each client has a bucket holding up to ``capacity`` tokens. Every request
spends one token, and tokens drip back at ``capacity`` per ``period`` seconds. A client can
burst up to ``capacity`` requests at once, then is held to the average rate. When the
bucket is empty, the answer is 429 with ``Retry-After``.

Two implementations share one interface, ``await limiter.acquire(key)``:

* :class:`TokenBucketLimiter` keeps buckets in this process. Fine for one gateway process,
  but N replicas would each allow the full rate (N times too much).
* :class:`RedisTokenBucketLimiter` keeps buckets in Redis, so every replica shares one
  count. If Redis is unreachable it falls back to an in-process bucket (see its docstring).
"""

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from redis.exceptions import RedisError

from insurewise_common.circuit_breaker import CircuitBreaker

logger = logging.getLogger("insurewise.gateway.rate_limit")


@dataclass(slots=True)
class _Bucket:
    tokens: float
    updated_at: float


@dataclass(frozen=True, slots=True)
class RateDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int  # 0 when allowed


class TokenBucketLimiter:
    def __init__(
        self,
        capacity: int,
        period_seconds: float = 60.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 50_000,
    ) -> None:
        self.capacity = capacity
        self.refill_per_second = capacity / period_seconds
        # Injectable clock: tests pass a fake clock instead of sleeping for a minute.
        self._clock = clock
        self._buckets: dict[str, _Bucket] = {}
        self._max_keys = max_keys

    def check(self, key: str) -> RateDecision:
        """Spend one token for ``key`` if available.

        No lock is needed: on asyncio's single thread this method runs start-to-finish
        without interruption (it contains no ``await``).
        """
        now = self._clock()
        bucket = self._buckets.get(key)
        if bucket is None:
            self._evict_if_full()
            bucket = self._buckets[key] = _Bucket(tokens=float(self.capacity), updated_at=now)
        else:
            elapsed = now - bucket.updated_at
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_per_second)
            bucket.updated_at = now

        if bucket.tokens >= 1:
            bucket.tokens -= 1
            return RateDecision(True, int(bucket.tokens), 0)

        wait = (1 - bucket.tokens) / self.refill_per_second
        return RateDecision(False, 0, max(1, math.ceil(wait)))

    async def acquire(self, key: str) -> RateDecision:
        """The shared async interface (the Redis limiter has to await the network)."""
        return self.check(key)

    def _evict_if_full(self) -> None:
        """Bound memory: a flood of distinct IPs must not grow the dict forever."""
        if len(self._buckets) < self._max_keys:
            return
        now = self._clock()
        full_after = self.capacity / self.refill_per_second
        # Buckets idle long enough to be full again carry no information: drop them.
        for k in [k for k, b in self._buckets.items() if now - b.updated_at >= full_after]:
            del self._buckets[k]
        if len(self._buckets) >= self._max_keys:  # still full: drop the oldest entry
            oldest = min(self._buckets, key=lambda k: self._buckets[k].updated_at)
            del self._buckets[oldest]


#: The whole read-refill-spend-write cycle runs INSIDE Redis as one Lua script. Redis runs
#: a script atomically (no other command interleaves), so two gateway replicas can never
#: both spend the last token. Time comes from Redis's own clock (TIME), not from each
#: replica, so clock differences between machines cannot skew the refill.
TOKEN_BUCKET_LUA = """
local capacity = tonumber(ARGV[1])
local refill_per_ms = tonumber(ARGV[2])
local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then
  tokens = capacity
  ts = now_ms
end
tokens = math.min(capacity, tokens + math.max(0, now_ms - ts) * refill_per_ms)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now_ms))
redis.call('PEXPIRE', KEYS[1], math.ceil(capacity / refill_per_ms) + 1000)
return {allowed, tostring(tokens)}
"""  # noqa: S105 - Lua source code; "TOKEN" means rate-limit tokens, not a password


class RedisTokenBucketLimiter:
    """Token bucket stored in Redis and shared by every gateway replica.

    Failure policy: rate limiting protects the services, but it must not take the whole
    site down with it. If Redis errors or times out, the request is judged by an
    in-process bucket instead (per replica: less precise, still bounded). A circuit
    breaker shared by all buckets stops trying Redis for a while after repeated failures,
    so an outage does not add a timeout to every request.

    Buckets expire on their own (PEXPIRE): an idle bucket is full anyway, so Redis memory
    stays bounded without any cleanup job.
    """

    def __init__(
        self,
        redis: Any,
        capacity: int,
        period_seconds: float = 60.0,
        *,
        breaker: CircuitBreaker,
        prefix: str = "insurewise:ratelimit",
    ) -> None:
        self.capacity = capacity
        self.refill_per_second = capacity / period_seconds
        self._prefix = prefix
        self._breaker = breaker
        # register_script sends the script's SHA1 (EVALSHA) and only uploads the full text
        # the first time Redis has not seen it (NOSCRIPT), saving bandwidth on every call.
        self._script = redis.register_script(TOKEN_BUCKET_LUA)
        self.fallback = TokenBucketLimiter(capacity, period_seconds)

    async def acquire(self, key: str) -> RateDecision:
        if self._breaker.allow():
            try:
                allowed, tokens = await self._script(
                    keys=[f"{self._prefix}:{key}"],
                    args=[self.capacity, self.refill_per_second / 1000],
                )
            except (RedisError, OSError) as exc:
                self._breaker.record_failure()
                logger.warning("redis rate limiter unavailable, using local bucket: %s", exc)
            else:
                self._breaker.record_success()
                remaining = float(tokens)
                if int(allowed) == 1:
                    return RateDecision(True, int(remaining), 0)
                wait = (1 - remaining) / self.refill_per_second
                return RateDecision(False, 0, max(1, math.ceil(wait)))
        return self.fallback.check(key)
