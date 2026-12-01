from dataclasses import dataclass
from datetime import date, timedelta

import pytest

from app.domain.status import InsuranceStatus, evaluate

TODAY = date(2026, 12, 1)


@dataclass
class P:
    start_date: date
    end_date: date
    policy_type: str = "comprehensive"


def year_ending(end: date, policy_type: str = "comprehensive") -> P:
    return P(end - timedelta(days=364), end, policy_type)


def test_active():
    result = evaluate([year_ending(TODAY + timedelta(days=100))], TODAY)
    assert result.status is InsuranceStatus.ACTIVE
    assert result.days_remaining == 100
    assert result.advice == []


@pytest.mark.parametrize(
    ("days_left", "status"), [(30, "expiring_soon"), (31, "active"), (0, "expiring_soon")]
)
def test_expiring_soon_boundary(days_left, status):
    result = evaluate([year_ending(TODAY + timedelta(days=days_left))], TODAY)
    assert result.status == status


def test_last_day_of_cover_still_counts_as_insured():
    result = evaluate([year_ending(TODAY)], TODAY)
    assert result.status is InsuranceStatus.EXPIRING_SOON
    assert result.days_remaining == 0


def test_renewal_already_bought_means_active():
    current = year_ending(TODAY + timedelta(days=10))
    renewal = P(current.end_date + timedelta(days=1), current.end_date + timedelta(days=365))
    result = evaluate([current, renewal], TODAY)
    assert result.status is InsuranceStatus.ACTIVE
    assert result.renewed is True
    assert "Already renewed" in result.message


def test_expired_recently_keeps_ncb_advice():
    result = evaluate([year_ending(TODAY - timedelta(days=45))], TODAY)
    assert result.status is InsuranceStatus.EXPIRED
    assert result.days_since_expiry == 45
    assert any("Renew within 45 day(s)" in a for a in result.advice)
    assert any("Rs 2,000" in a for a in result.advice)


def test_expired_long_ago_loses_ncb():
    result = evaluate([year_ending(TODAY - timedelta(days=400))], TODAY)
    assert any("usually lost" in a for a in result.advice)


def test_latest_past_policy_is_reported():
    old = year_ending(TODAY - timedelta(days=500))
    recent = year_ending(TODAY - timedelta(days=10))
    assert evaluate([recent, old], TODAY).policy is recent


def test_not_insured():
    result = evaluate([], TODAY)
    assert result.status is InsuranceStatus.NOT_INSURED
    assert result.policy is None


def test_future_policy_is_not_cover_today():
    future = P(TODAY + timedelta(days=3), TODAY + timedelta(days=368))
    result = evaluate([future], TODAY)
    assert result.status is InsuranceStatus.NOT_INSURED
    assert result.next_policy_start == TODAY + timedelta(days=3)


@pytest.mark.parametrize(
    ("policy_type", "phrase"),
    [("third_party", "third-party cover only"), ("own_damage", "own damage only")],
)
def test_policy_type_advice(policy_type, phrase):
    result = evaluate([year_ending(TODAY + timedelta(days=200), policy_type)], TODAY)
    assert any(phrase in a for a in result.advice)


def test_custom_expiring_window():
    result = evaluate([year_ending(TODAY + timedelta(days=50))], TODAY, expiring_soon_days=60)
    assert result.status is InsuranceStatus.EXPIRING_SOON
