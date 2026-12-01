"""Policy rules: numbers, cover dates, free-look period and refunds. Pure functions."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

CATEGORY_CODES = {"health": "HLT", "motor_car": "CAR", "motor_bike": "BIK", "term_life": "TRM"}

#: Free-look period in days: a new policyholder may cancel and get a refund. IRDAI's
#: 2024 policyholder-protection rules give 30 days for new life and health policies.
#: Motor policies have no free-look period.
FREE_LOOK_DAYS = {"health": 30, "term_life": 30, "motor_car": 0, "motor_bike": 0}


def policy_number(category: str, issued_on: date, order_id: int) -> str:
    """e.g. IW/HLT/2026/000042: brand / product line / year / unique sequence."""
    return f"IW/{CATEGORY_CODES[category]}/{issued_on.year}/{order_id:06d}"


def add_years(day: date, years: int) -> date:
    """Same day N years later; 29 Feb becomes 28 Feb in a non-leap year."""
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=28)


def cover_period(category: str, quote_request: dict, start: date) -> tuple[date, date]:
    """Health and motor cover one year; term life covers its chosen term.

    The end date is the day BEFORE the anniversary: 1 Dec 2026 -> 30 Nov 2027 is exactly
    one year of cover.
    """
    years = int(quote_request.get("term_years", 1)) if category == "term_life" else 1
    return start, add_years(start, years) - timedelta(days=1)


def age_on(date_of_birth: date, on: date) -> int:
    """Completed years: the birthday this year counts only once it has happened."""
    had_birthday = (on.month, on.day) >= (date_of_birth.month, date_of_birth.day)
    return on.year - date_of_birth.year - (0 if had_birthday else 1)


def free_look_until(category: str, cover_start: date) -> date | None:
    days = FREE_LOOK_DAYS.get(category, 0)
    return cover_start + timedelta(days=days) if days else None


def free_look_refund(total_paise: int, cover_start: date, today: date) -> int:
    """Premium minus a pro-rata charge for the days already covered (simplified).

    Real policies may also deduct stamp duty and medical-test costs.
    """
    days_covered = max((today - cover_start).days, 0)
    charge = (Decimal(total_paise) * days_covered / 365).quantize(Decimal("1"), ROUND_HALF_UP)
    return max(total_paise - int(charge), 0)
