from datetime import date

import pytest

from app.domain import policy
from app.domain.state import OrderStatus, Trigger, can, next_status
from insurewise_common.errors import ConflictError

S, T = OrderStatus, Trigger


@pytest.mark.parametrize(
    ("current", "trigger", "expected"),
    [
        (S.PENDING_PAYMENT, T.PAYMENT_SUCCEEDED, S.ISSUED),
        (S.PENDING_PAYMENT, T.PAYMENT_FAILED, S.PAYMENT_FAILED),
        (S.PAYMENT_FAILED, T.RETRY_PAYMENT, S.PENDING_PAYMENT),
        (S.PAYMENT_FAILED, T.CANCEL, S.CANCELLED),
        (S.ISSUED, T.FREE_LOOK_REFUND, S.REFUNDED),
    ],
)
def test_allowed_transitions(current, trigger, expected):
    assert next_status(current, trigger) is expected


@pytest.mark.parametrize(
    ("current", "trigger"),
    [
        (S.ISSUED, T.CANCEL),  # issued policies are cancelled only through free-look
        (S.CANCELLED, T.PAYMENT_SUCCEEDED),
        (S.REFUNDED, T.FREE_LOOK_REFUND),
        (S.PENDING_PAYMENT, T.FREE_LOOK_REFUND),
        (S.ISSUED, T.PAYMENT_FAILED),
    ],
)
def test_forbidden_transitions(current, trigger):
    assert not can(current, trigger)
    with pytest.raises(ConflictError) as info:
        next_status(current, trigger)
    assert info.value.code == "INVALID_ORDER_STATE"


def test_policy_number():
    assert policy.policy_number("health", date(2026, 12, 1), 42) == "IW/HLT/2026/000042"


@pytest.mark.parametrize(
    ("start", "years", "expected"),
    [(date(2026, 12, 1), 1, date(2027, 12, 1)), (date(2028, 2, 29), 1, date(2029, 2, 28))],
)
def test_add_years(start, years, expected):
    assert policy.add_years(start, years) == expected


def test_cover_periods():
    start = date(2026, 12, 1)
    assert policy.cover_period("health", {}, start) == (start, date(2027, 11, 30))
    assert policy.cover_period("term_life", {"term_years": 30}, start)[1] == date(2056, 11, 30)


@pytest.mark.parametrize(
    ("dob", "on", "age"),
    [
        (date(1996, 12, 1), date(2026, 12, 1), 30),  # birthday today: counts
        (date(1996, 12, 2), date(2026, 12, 1), 29),  # birthday tomorrow: not yet
    ],
)
def test_age_on(dob, on, age):
    assert policy.age_on(dob, on) == age


def test_free_look_rules():
    start = date(2026, 12, 1)
    assert policy.free_look_until("health", start) == date(2026, 12, 31)
    assert policy.free_look_until("motor_car", start) is None
    assert policy.free_look_refund(36_500, start, start) == 36_500  # day 0: everything back
    assert policy.free_look_refund(36_500, start, date(2026, 12, 11)) == 35_500  # 10 days charged
