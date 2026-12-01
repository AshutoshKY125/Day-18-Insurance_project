from insurewise_common.circuit_breaker import BreakerState, CircuitBreaker


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_opens_after_threshold_failures():
    breaker = CircuitBreaker(failure_threshold=2, reset_timeout_seconds=30, clock=Clock())
    assert breaker.allow()
    breaker.record_failure()
    assert breaker.state is BreakerState.CLOSED  # one failure is not a pattern
    breaker.record_failure()
    assert breaker.state is BreakerState.OPEN
    assert not breaker.allow()


def test_success_resets_the_failure_count():
    breaker = CircuitBreaker(failure_threshold=2, clock=Clock())
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    assert breaker.state is BreakerState.CLOSED


def test_half_open_allows_exactly_one_trial_then_closes_on_success():
    clock = Clock()
    breaker = CircuitBreaker(failure_threshold=1, reset_timeout_seconds=30, clock=clock)
    breaker.record_failure()
    clock.now += 30
    assert breaker.state is BreakerState.HALF_OPEN
    assert breaker.allow()  # the trial
    assert not breaker.allow()  # nobody else while the trial runs
    breaker.record_success()
    assert breaker.state is BreakerState.CLOSED
    assert breaker.allow()


def test_failed_trial_reopens_for_a_full_cool_down():
    clock = Clock()
    breaker = CircuitBreaker(failure_threshold=3, reset_timeout_seconds=30, clock=clock)
    for _ in range(3):
        breaker.record_failure()
    clock.now += 31
    assert breaker.allow()
    breaker.record_failure()  # a single failed trial is enough to re-open
    assert breaker.state is BreakerState.OPEN
    clock.now += 29
    assert not breaker.allow()
    clock.now += 1
    assert breaker.allow()
