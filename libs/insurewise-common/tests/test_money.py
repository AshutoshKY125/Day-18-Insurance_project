from decimal import Decimal

import pytest

from insurewise_common.money import (
    apply_rate_bps,
    format_inr,
    gst_breakup,
    paise_to_rupees,
    rupees_to_paise,
)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("0", 0), ("1", 100), ("12.34", 1234), (Decimal("99.995"), 10000), (250, 25000), ("0.005", 1)],
)
def test_rupees_to_paise(amount, expected):
    assert rupees_to_paise(amount) == expected


def test_rupees_to_paise_rejects_float():
    with pytest.raises(TypeError):
        rupees_to_paise(10.5)


def test_paise_to_rupees():
    assert paise_to_rupees(123456) == Decimal("1234.56")


def test_gst_breakup_18_percent():
    gst, total = gst_breakup(1_000_000)  # ₹10,000
    assert gst == 180_000
    assert total == 1_180_000


def test_apply_rate_rounds_half_up():
    assert apply_rate_bps(5, 1000) == 1  # 0.5 paise -> 1


@pytest.mark.parametrize(
    ("paise", "expected"),
    [
        (0, "₹0.00"),
        (99, "₹0.99"),
        (100000, "₹1,000.00"),
        (12345678, "₹1,23,456.78"),
        (1000000000, "₹1,00,00,000.00"),
        (-50050, "-₹500.50"),
    ],
)
def test_format_inr_indian_grouping(paise, expected):
    assert format_inr(paise) == expected


def test_format_inr_without_symbol():
    assert format_inr(150000, with_symbol=False) == "1,500.00"
