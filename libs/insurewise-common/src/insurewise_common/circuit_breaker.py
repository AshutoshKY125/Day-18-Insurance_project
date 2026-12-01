"""A minimal circuit breaker: stop calling a dependency that keeps failing.

Like the electrical breaker in a house: after repeated faults it "opens" and cuts the
circuit, so we stop wasting time (and the struggling service's capacity) on calls that will
fail anyway. After a cool-down it lets ONE trial call through ("half-open"): success closes
the circuit again, and failure re-opens it.

    closed --(N failures)--> open --(reset timeout)--> half-open --(success)--> closed
                               ^                            |
                               '----------(failure)---------'

Not thread-safe: intended for one asyncio event loop (one process), where code between
``await`` points never runs concurrently.
"""

import time
from collections.abc import Callable
from enum import StrEnum


class BreakerState(StrEnum):
    CLOSED = "closed"  # normal: calls go through
    OPEN = "open"  # failing: calls are refused immediately
    HALF_OPEN = "half_open"  # cooling down done: one trial call allowed


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 3,
        reset_timeout_seconds: float = 30.0,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout_seconds
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._trial_in_flight = False

    @property
    def state(self) -> BreakerState:
        if self._opened_at is None:
            return BreakerState.CLOSED
        if self._clock() - self._opened_at >= self.reset_timeout:
            return BreakerState.HALF_OPEN
        return BreakerState.OPEN

    def allow(self) -> bool:
        """Should we attempt the call now?"""
        state = self.state
        if state is BreakerState.CLOSED:
            return True
        if state is BreakerState.HALF_OPEN and not self._trial_in_flight:
            self._trial_in_flight = True  # exactly one trial call
            return True
        return False

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None
        self._trial_in_flight = False

    def record_failure(self) -> None:
        self._failures += 1
        if self._trial_in_flight or self._failures >= self.failure_threshold:
            self._opened_at = self._clock()  # (re)open and restart the cool-down
        self._trial_in_flight = False
