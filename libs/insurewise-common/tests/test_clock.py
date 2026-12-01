from datetime import UTC, date, datetime, timedelta

from insurewise_common import clock


def test_ist_offset():
    assert clock.IST.utcoffset(None) == timedelta(hours=5, minutes=30)


def test_today_ist_is_ahead_of_utc_just_after_midnight(monkeypatch):
    # 20:00 UTC on 1 Dec is already 01:30 on 2 Dec in India.
    monkeypatch.setattr(clock, "utcnow", lambda: datetime(2026, 12, 1, 20, 0, tzinfo=UTC))
    assert clock.today_ist() == date(2026, 12, 2)
    assert clock.now_ist().hour == 1


def test_today_ist_same_day(monkeypatch):
    monkeypatch.setattr(clock, "utcnow", lambda: datetime(2026, 12, 1, 10, 0, tzinfo=UTC))
    assert clock.today_ist() == date(2026, 12, 1)
