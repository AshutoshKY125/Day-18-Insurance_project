"""Time helpers for an India-facing product. No third-party dependencies.

Store and compare instants in **UTC**. But some business rules are about *calendar dates
in India*: "is this policy valid today?" must use the Indian date. Between 00:00 and
05:30 IST the UTC date is still yesterday, so a policy expiring "today" would look valid
for 5.5 extra hours if we used the UTC date.

India Standard Time is a fixed UTC+05:30 with no daylight saving, so a fixed offset is
exact. (``zoneinfo.ZoneInfo("Asia/Kolkata")`` would also work, but on Windows it needs the
extra ``tzdata`` package.)
"""

from datetime import UTC, date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def utcnow() -> datetime:
    """Current time as a timezone-aware UTC datetime.

    ``datetime.utcnow()`` (deprecated) returns a *naive* datetime with no timezone, which
    is silently wrong as soon as it is compared with an aware one or shown to a user in IST.
    """
    return datetime.now(UTC)


def now_ist() -> datetime:
    return utcnow().astimezone(IST)


def today_ist() -> date:
    """Today's calendar date in India."""
    return now_ist().date()
