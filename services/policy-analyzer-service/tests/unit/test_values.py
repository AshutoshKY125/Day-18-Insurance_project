import pytest

from app.engine.values import (
    ExtractedValue,
    ValueKind,
    find_age,
    find_count,
    find_duration,
    find_hours,
    find_money,
    find_percent,
    find_terms,
    parse_number,
)


@pytest.mark.parametrize(
    ("token", "paren", "expected"),
    [
        ("36", None, 36),
        ("thirty six", None, 36),
        ("thirty-six", None, 36),
        ("thirty six", "36", 36),
        ("twenty four", None, 24),
        ("sixty", None, 60),
        ("fifteen", None, 15),
        ("1,00,000", None, 100000),
    ],
)
def test_parse_number(token, paren, expected):
    assert parse_number(token, paren) == expected


@pytest.mark.parametrize(
    ("text", "kind", "number", "unit"),
    [
        ("after thirty six (36) months of cover", ValueKind.MONTHS, 36, "months"),
        ("after 3 years of continuous cover", ValueKind.MONTHS, 36, "months"),  # converted
        ("within 30 days of discharge", ValueKind.DAYS, 30, "days"),
        ("a 2 year wait", ValueKind.YEARS, 2, "years"),
    ],
)
def test_durations(text, kind, number, unit):
    value = find_duration(text, kind)
    assert (value.number, value.kind.value) == (number, unit)


def test_days_are_not_converted_to_months():
    assert find_duration("within 30 days", ValueKind.MONTHS) is None


@pytest.mark.parametrize(
    ("text", "rupees"),
    [
        ("limited to Rs. 40,000 per eye", 40000),
        ("Rs 1,500", 1500),
        ("INR 2 lakh", 200000),
        ("deductible of Rs. 3 lakhs", 300000),
        ("Rs. 1.5 crore", 15000000),
    ],
)
def test_money(text, rupees):
    assert find_money(text).number == rupees


def test_other_finders():
    assert find_percent("20 per cent of the claim").number == 20
    assert find_percent("up to 1% of SI").number == 1
    assert find_hours("within forty eight (48) hours").number == 48
    assert find_count("a maximum of two (2) claims").number == 2
    assert find_age("attains the age of 80 years").number == 80
    assert find_age("over 65 years of age").number == 65
    assert find_terms("cosmetic surgery and obesity", ("obesity", "cosmetic", "war")).items == (
        "obesity",
        "cosmetic",
    )
    assert find_percent("no numbers here") is None


@pytest.mark.parametrize(
    ("value", "display"),
    [
        (ExtractedValue(ValueKind.PERCENT, 20.0), "20%"),
        (ExtractedValue(ValueKind.PERCENT, 2.5), "2.5%"),
        (ExtractedValue(ValueKind.RUPEES, 40000.0), "₹40,000"),
        (ExtractedValue(ValueKind.MONTHS, 1.0), "1 month"),
        (ExtractedValue(ValueKind.MONTHS, 36.0), "36 months"),
        (ExtractedValue(ValueKind.HOURS, 24.0), "24 hours"),
        (ExtractedValue(ValueKind.COUNT, 2.0), "2 claims"),
        (ExtractedValue(ValueKind.AGE, 80.0), "age 80"),
        (ExtractedValue(ValueKind.LIST, items=("a", "b")), "a, b"),
    ],
)
def test_display(value, display):
    assert value.display == display
