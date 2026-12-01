"""Money helpers. All amounts are stored as integer **paise** (1 rupee = 100 paise).

Why not float? Binary floating point cannot represent most decimal fractions exactly:
``0.1 + 0.2 == 0.30000000000000004``. Over thousands of premiums, refunds and taxes those
tiny errors add up and the books stop balancing. Integers are exact. ``Decimal`` is used
only at the edges: when parsing user input and when formatting for display.
"""

from decimal import ROUND_HALF_UP, Decimal

PAISE_PER_RUPEE = 100

#: GST on insurance premiums in India: 18 %, held in basis points (1 bp = 0.01 %).
GST_RATE_BPS = 1800


def rupees_to_paise(amount: Decimal | int | str) -> int:
    """Convert rupees to paise, rounding half-up to the nearest paisa.

    ``float`` is rejected on purpose: by the time a value is a float, precision may
    already be lost. Pass a ``str`` or ``Decimal`` instead.
    """
    if isinstance(amount, float):
        raise TypeError("Use str or Decimal for money, never float.")
    value = Decimal(str(amount)) * PAISE_PER_RUPEE
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def paise_to_rupees(paise: int) -> Decimal:
    """Convert paise to a ``Decimal`` rupee amount with two decimal places."""
    return (Decimal(paise) / PAISE_PER_RUPEE).quantize(Decimal("0.01"))


def apply_rate_bps(paise: int, rate_bps: int) -> int:
    """Return ``rate_bps`` basis points of ``paise``, rounded half-up."""
    value = Decimal(paise) * Decimal(rate_bps) / Decimal(10_000)
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def gst_breakup(base_premium_paise: int, rate_bps: int = GST_RATE_BPS) -> tuple[int, int]:
    """Return ``(gst_paise, total_paise)`` for a base premium."""
    gst = apply_rate_bps(base_premium_paise, rate_bps)
    return gst, base_premium_paise + gst


def format_inr(paise: int, *, with_symbol: bool = True) -> str:
    """Format paise in Indian digit grouping: 12345678 -> ``₹1,23,456.78``.

    India groups the last three digits, then every two (lakh, crore), unlike the
    western 3-3-3 grouping.
    """
    sign = "-" if paise < 0 else ""
    rupees, fraction = divmod(abs(paise), PAISE_PER_RUPEE)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join([*groups, tail])
    symbol = "₹" if with_symbol else ""
    return f"{sign}{symbol}{digits}.{fraction:02d}"
