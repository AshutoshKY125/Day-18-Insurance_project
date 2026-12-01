"""Every assumption the planner makes, in ONE place, with the reason for it.

A planning tool that hides its assumptions is a sales tool. These numbers are published
through ``GET /api/v1/advisor/assumptions`` so users can see, and question, how their
recommendation was calculated.
"""

from dataclasses import asdict, dataclass
from decimal import Decimal

LAKH = 100_000 * 100  # paise
CRORE = 100 * LAKH

ASSUMPTIONS_VERSION = "2026.12.1"


@dataclass(frozen=True)
class Assumptions:
    inflation_percent: Decimal = Decimal("6.0")
    safe_return_percent: Decimal = Decimal("7.5")
    expense_continuation_percent: int = 70
    retirement_age: int = 60
    child_independence_age: int = 25
    parent_support_years: int = 15
    min_term_years: int = 10
    max_maturity_age: int = 75
    life_rounding_paise: int = 10 * LAKH
    min_life_cover_paise: int = 25 * LAKH
    rule_of_thumb_low_multiple: int = 10
    rule_of_thumb_high_multiple: int = 15
    emergency_fund_months: int = 6
    super_top_up_threshold_paise: int = 15 * LAKH
    base_health_policy_paise: int = 5 * LAKH
    zero_dep_max_car_age: int = 5

    @property
    def real_return(self) -> Decimal:
        """Return after inflation: (1 + 7.5%) / (1 + 6%) - 1, about 1.42% a year."""
        return (1 + self.safe_return_percent / 100) / (1 + self.inflation_percent / 100) - 1


DEFAULT = Assumptions()

#: Health cover for one adult, by city tier: hospital costs in metros are much higher.
HEALTH_BASE_BY_TIER = {"metro": 10 * LAKH, "tier2": 7 * LAKH, "tier3": 5 * LAKH}
#: Extra floater cover per additional family member (up to two extra steps).
HEALTH_STEP_PER_MEMBER = 5 * LAKH
#: Separate senior-citizen policy for dependent parents, by city tier.
PARENTS_BASE_BY_TIER = {"metro": 10 * LAKH, "tier2": 7 * LAKH, "tier3": 5 * LAKH}

#: How large a term cover insurers usually accept, as a multiple of annual income.
#: Younger buyers can get higher multiples because more working years lie ahead.
INSURER_INCOME_MULTIPLES = ((34, 25), (44, 20), (50, 15), (99, 10))

EXPLANATIONS = {
    "inflation_percent": "Long-run Indian consumer inflation; expenses grow by this much a year.",
    "safe_return_percent": "What the family could earn on the payout in safe instruments "
    "(fixed deposits, debt funds).",
    "expense_continuation_percent": "Share of today's household expenses that continue without "
    "you (your own costs stop).",
    "retirement_age": "Age until which your income would have supported a non-earning spouse.",
    "child_independence_age": "Age by which children are assumed to support themselves.",
    "parent_support_years": "Years of support assumed for dependent parents.",
    "max_maturity_age": "Latest age most term plans cover you until.",
    "emergency_fund_months": "Months of expenses to keep in easily accessible savings.",
    "super_top_up_threshold_paise": "Above this cover, a base policy + super top-up is usually "
    "cheaper than one big policy.",
}


def as_public_dict(assumptions: Assumptions = DEFAULT) -> dict:
    data = {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(assumptions).items()}
    data["real_return_percent"] = f"{assumptions.real_return * 100:.2f}"
    return {
        "version": ASSUMPTIONS_VERSION,
        "values": data,
        "health_base_by_city_tier_paise": HEALTH_BASE_BY_TIER,
        "parents_cover_by_city_tier_paise": PARENTS_BASE_BY_TIER,
        "insurer_income_multiples": [
            {"up_to_age": age, "max_multiple": m} for age, m in INSURER_INCOME_MULTIPLES
        ],
        "explanations": EXPLANATIONS,
    }
