"""Step 3: pull numbers out of legal sentences ("thirty six (36) months", "Rs. 40,000",
"20 per cent", "within 24 hours") and normalise them into typed values.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum

from insurewise_common.money import format_inr


class ValueKind(StrEnum):
    DAYS = "days"
    MONTHS = "months"
    YEARS = "years"
    HOURS = "hours"
    PERCENT = "percent"
    RUPEES = "rupees"
    COUNT = "count"
    AGE = "age"
    LIST = "list"


@dataclass(frozen=True, slots=True)
class ExtractedValue:
    kind: ValueKind
    number: float | None = None
    items: tuple[str, ...] = field(default_factory=tuple)

    @property
    def display(self) -> str:
        if self.kind is ValueKind.LIST:
            return ", ".join(self.items)
        assert self.number is not None  # noqa: S101 - every non-list value has a number
        n = int(self.number) if self.number == int(self.number) else self.number
        if self.kind is ValueKind.PERCENT:
            return f"{n}%"
        if self.kind is ValueKind.RUPEES:
            return format_inr(round(self.number * 100)).removesuffix(".00")
        if self.kind is ValueKind.AGE:
            return f"age {n}"
        if self.kind is ValueKind.COUNT:
            return f"{n} claim{'s' if n != 1 else ''}"
        unit = self.kind.value.rstrip("s")
        return f"{n} {unit}{'s' if n != 1 else ''}"


_UNITS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18,
}  # fmt: skip
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}  # fmt: skip
_WORD_NUMBER = (
    r"(?:(?:" + "|".join(_TENS) + r")(?:[\s-](?:" + "|".join(list(_UNITS)[:9]) + r"))?"
    r"|" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")"
)
# A number: digits (with Indian commas) OR words, optionally followed by digits in
# brackets, as legal drafting loves "thirty six (36)".
NUMBER = (
    rf"(?P<num>\d{{1,3}}(?:,\d{{2,3}})*(?:\.\d+)?|\d+|{_WORD_NUMBER})(?:\s*\((?P<paren>\d+)\))?"
)


def parse_number(token: str, paren: str | None = None) -> float:
    if paren:  # "thirty six (36)": the bracketed digits are authoritative
        return float(paren)
    token = token.lower().replace(",", "").strip()
    try:
        return float(token)
    except ValueError:
        pass
    parts = re.split(r"[\s-]+", token)
    total = 0
    for part in parts:
        total += _TENS.get(part, 0) + _UNITS.get(part, 0)
    return float(total)


_DURATION = re.compile(rf"{NUMBER}\s*(?P<unit>days?|months?|years?)\b", re.IGNORECASE)
_HOURS = re.compile(rf"{NUMBER}\s*hours?\b", re.IGNORECASE)
_PERCENT = re.compile(r"(?P<num>\d{1,3}(?:\.\d+)?)\s*(?:%|per\s?cent\b|percent\b)", re.IGNORECASE)
_MONEY = re.compile(
    r"(?:Rs\.?|INR)\s*(?P<num>\d[\d,]*(?:\.\d+)?)(?:\s*(?P<scale>lakhs?|lacs?|crores?)\b)?",
    re.IGNORECASE,
)
_COUNT = re.compile(rf"{NUMBER}\s*claims?\b", re.IGNORECASE)
_AGE = re.compile(
    r"\bage of\s*(?P<num>\d{2,3})\b|\b(?P<num2>\d{2,3})\s*years of age\b", re.IGNORECASE
)

_SCALE = {"lakh": 100_000, "lac": 100_000, "crore": 10_000_000}


def find_duration(text: str, kind: ValueKind | None = None) -> ExtractedValue | None:
    """First duration in ``text`` expressed in ``kind`` units.

    Years are converted when months are wanted ("3 years" -> 36 months), because policies
    mix both for the same idea. Days are never converted to months (30 days is not
    "1 month" in insurance wording, and the two units usually mean different clauses).
    """
    for m in _DURATION.finditer(text):
        unit = m.group("unit").lower().rstrip("s") + "s"
        number = parse_number(m.group("num"), m.group("paren"))
        if kind is None or unit == kind.value:
            return ExtractedValue(ValueKind(unit), number)
        if kind is ValueKind.MONTHS and unit == ValueKind.YEARS.value:
            return ExtractedValue(ValueKind.MONTHS, number * 12)
    return None


def find_hours(text: str) -> ExtractedValue | None:
    m = _HOURS.search(text)
    return (
        ExtractedValue(ValueKind.HOURS, parse_number(m.group("num"), m.group("paren")))
        if m
        else None
    )


def find_percent(text: str) -> ExtractedValue | None:
    m = _PERCENT.search(text)
    return ExtractedValue(ValueKind.PERCENT, float(m.group("num"))) if m else None


def find_money(text: str) -> ExtractedValue | None:
    m = _MONEY.search(text)
    if not m:
        return None
    amount = float(m.group("num").replace(",", ""))
    if scale := m.group("scale"):
        amount *= _SCALE[scale.lower().rstrip("s")]
    return ExtractedValue(ValueKind.RUPEES, amount)


def find_count(text: str) -> ExtractedValue | None:
    m = _COUNT.search(text)
    return (
        ExtractedValue(ValueKind.COUNT, parse_number(m.group("num"), m.group("paren")))
        if m
        else None
    )


def find_age(text: str) -> ExtractedValue | None:
    m = _AGE.search(text)
    if not m:
        return None
    return ExtractedValue(ValueKind.AGE, float(m.group("num") or m.group("num2")))


def find_terms(text: str, terms: tuple[str, ...]) -> ExtractedValue | None:
    lowered = text.lower()
    found = tuple(t for t in terms if t in lowered)
    return ExtractedValue(ValueKind.LIST, items=found) if found else None


def find_value(text: str, kind: ValueKind, terms: tuple[str, ...] = ()) -> ExtractedValue | None:
    """Dispatch to the right finder for a rule's value kind."""
    if kind in (ValueKind.DAYS, ValueKind.MONTHS, ValueKind.YEARS):
        return find_duration(text, kind)
    finders = {
        ValueKind.HOURS: find_hours,
        ValueKind.PERCENT: find_percent,
        ValueKind.RUPEES: find_money,
        ValueKind.COUNT: find_count,
        ValueKind.AGE: find_age,
    }
    if kind is ValueKind.LIST:
        return find_terms(text, terms)
    return finders[kind](text)
