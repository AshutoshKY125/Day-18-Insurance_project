"""How much insurance does this person actually need? Pure functions over a profile.

Approach for life cover: the **needs-based method** used by financial planners.
    family's future living costs (present value) + debts + goals
  - money the family already has (savings + existing life cover)
  = cover to buy
It is cross-checked against the popular "10-15x income" rule of thumb and against what
insurers will actually sell (income multiples by age).

Everything is in integer paise; Decimal is used for the one compound-interest formula.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.domain.assumptions import (
    ASSUMPTIONS_VERSION,
    DEFAULT,
    HEALTH_BASE_BY_TIER,
    HEALTH_STEP_PER_MEMBER,
    INSURER_INCOME_MULTIPLES,
    LAKH,
    PARENTS_BASE_BY_TIER,
    Assumptions,
)
from app.schemas import (
    CoveragePlan,
    EmergencyFund,
    HealthPlan,
    LifePlan,
    Line,
    MotorPlan,
    ProfileIn,
    Suggestions,
)
from insurewise_common.clock import utcnow
from insurewise_common.money import format_inr

DISCLAIMER = (
    "General guidance based on the figures you entered and the published assumptions. "
    "It is not personalised financial advice; consider speaking to a SEBI-registered "
    "investment adviser for complex situations."
)


def inr(paise: int) -> str:
    """Whole-rupee display: 2,50,00,000.00 -> "₹2,50,00,000"."""
    return format_inr(paise).removesuffix(".00")


def lakh_text(paise: int) -> str:
    """Human-scale amounts: 1.5 crore / 40 lakh / 75,000."""
    if paise >= 100 * LAKH:
        crores = Decimal(paise) / (100 * LAKH)
        return f"₹{crores.quantize(Decimal('0.01')).normalize():f} crore"
    if paise >= LAKH:
        lakhs = Decimal(paise) / LAKH
        return f"₹{lakhs.quantize(Decimal('0.1')).normalize():f} lakh"
    return inr(paise)


def round_up(paise: int, step: int) -> int:
    """Round UP to a multiple of ``step`` (cover is sold in round amounts; never round down
    a safety net). -(-a // b) is integer ceiling division."""
    return -(-paise // step) * step


def annuity_factor(rate: Decimal, years: int) -> Decimal:
    """Present value of 1 rupee a year for ``years`` years at ``rate``.

    PV = (1 - (1 + r)^-n) / r. A lump sum of PV x yearly_need, invested at r, pays out
    yearly_need every year for n years and then runs out. With r = 0 it is simply n.
    """
    if years <= 0:
        return Decimal(0)
    if rate == 0:
        return Decimal(years)
    return (1 - (1 + rate) ** -years) / rate


def _line(label: str, paise: int) -> Line:
    return Line(label=label, amount_paise=paise, display=inr(paise))


def _paise(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def support_years(p: ProfileIn, a: Assumptions = DEFAULT) -> int:
    """For how many years would the family depend on this income?"""
    years = 0
    if p.children_ages:
        years = max(years, a.child_independence_age - min(p.children_ages))
    if p.has_spouse and p.spouse_annual_income_paise == 0:
        years = max(years, a.retirement_age - p.age)
    if p.dependent_parents:
        years = max(years, a.parent_support_years)
    return max(years, 0)


def insurer_limit(p: ProfileIn) -> int:
    multiple = next(m for max_age, m in INSURER_INCOME_MULTIPLES if p.age <= max_age)
    return p.annual_income_paise * multiple


def plan_life(p: ProfileIn, a: Assumptions = DEFAULT) -> LifePlan:
    limit = insurer_limit(p)
    if not p.has_dependants:
        return LifePlan(
            needed=False,
            recommended_cover_paise=0,
            recommended_display="₹0",
            term_years=None,
            calculation=[],
            rule_of_thumb=None,
            insurer_limit_paise=limit,
            above_insurer_limit=False,
            reasons=[
                "Nobody depends on your income today, so life insurance would protect no one.",
                "Revisit this when you marry, have children, take a joint loan or start "
                "supporting your parents. Buying younger is cheaper, but not if you pay for "
                "years of cover nobody needs.",
            ],
        )

    years = support_years(p, a)
    yearly_family_cost = p.monthly_expenses_paise * 12 * a.expense_continuation_percent // 100
    yearly_need = max(yearly_family_cost - p.spouse_annual_income_paise, 0)
    exact = Decimal(yearly_need) * annuity_factor(a.real_return, years)
    # A 30-year estimate shown to the paisa ("Rs 1,25,76,949.64") suggests a precision that
    # does not exist (false precision). Round the estimate to the nearest Rs 1,000.
    living_costs = round(_paise(exact), -5)
    loans = p.home_loan_paise + p.other_loans_paise
    gross = living_costs + loans + p.future_goals_paise
    net = gross - p.liquid_savings_paise - p.existing_life_cover_paise

    # Amounts carry their own sign (+/-), so labels don't repeat it.
    calculation = [
        _line(
            f"Family living costs for {years} years (today's money, after inflation)", living_costs
        ),
    ]
    if loans:
        calculation.append(_line("Loans to repay, so the family keeps the house", loans))
    if p.future_goals_paise:
        calculation.append(_line("Future goals (education, marriage...)", p.future_goals_paise))
    if p.liquid_savings_paise:
        calculation.append(_line("Savings the family could use", -p.liquid_savings_paise))
    if p.existing_life_cover_paise:
        calculation.append(_line("Life cover you already have", -p.existing_life_cover_paise))

    reasons = []
    if net <= 0:
        recommended = 0
        reasons.append(
            "Your savings and existing cover already meet your family's needs. "
            "Review this after any big change (new child, new loan)."
        )
    else:
        recommended = max(round_up(net, a.life_rounding_paise), a.min_life_cover_paise)
        reasons.append(
            f"If you died tomorrow, {lakh_text(recommended)} invested safely would replace "
            f"your support for {years} years and clear your debts."
        )
    calculation.append(_line("Cover to buy (rounded up)", recommended))

    term = min(max(years, a.min_term_years), a.max_maturity_age - p.age)
    above_limit = recommended > limit
    if above_limit:
        reasons.append(
            f"Insurers usually sell at most about {lakh_text(limit)} to someone of your age "
            "and income. Buy what you can now and increase cover as your income grows."
        )
    if p.spouse_annual_income_paise:
        reasons.append("Your spouse's income reduces how much cover you need.")
    if p.smoker:
        reasons.append("As a tobacco user your premium will be higher; quit for a year and "
                       "many insurers re-rate you as a non-smoker.")  # fmt: skip

    low = p.annual_income_paise * a.rule_of_thumb_low_multiple
    high = p.annual_income_paise * a.rule_of_thumb_high_multiple
    return LifePlan(
        needed=recommended > 0,
        recommended_cover_paise=recommended,
        recommended_display=lakh_text(recommended) if recommended else "₹0",
        term_years=term if recommended else None,
        calculation=calculation,
        rule_of_thumb=f"The common rule of 10-15x income gives {lakh_text(low)} to "
        f"{lakh_text(high)}; the calculation above is based on YOUR family's actual needs.",
        insurer_limit_paise=limit,
        above_insurer_limit=above_limit,
        reasons=reasons,
    )


def _covered_people(p: ProfileIn) -> str:
    people = ["you"]
    if p.has_spouse:
        people.append("your spouse")
    if p.children_ages:
        n = len(p.children_ages)
        people.append(f"{n} child{'ren' if n > 1 else ''}")
    return ", ".join(people[:-1]) + (" and " if len(people) > 1 else "") + people[-1]


def plan_health(p: ProfileIn, a: Assumptions = DEFAULT) -> HealthPlan:
    tier = p.city_tier.value
    members = 1 + int(p.has_spouse) + len(p.children_ages)
    cover = HEALTH_BASE_BY_TIER[tier] + HEALTH_STEP_PER_MEMBER * min(members - 1, 2)
    gap = max(cover - p.existing_health_cover_paise, 0)

    reasons = [
        f"Hospital costs in a {tier.replace('tier', 'tier-')} city mean about "
        f"{lakh_text(cover)} protects {_covered_people(p)} from a major illness or accident.",
    ]
    if members > 1:
        reasons.append("One family floater policy shares the cover between everyone; cheaper "
                       "than separate policies for young families.")  # fmt: skip
    if p.employer_health_cover_paise:
        reasons.append(
            f"Your employer's {lakh_text(p.employer_health_cover_paise)} cover is a bonus, not "
            "a plan: it ends when you change jobs, often exactly when you need it."
        )
    if p.pre_existing_conditions:
        reasons.append("With an existing illness, compare waiting periods first: a plan that "
                       "covers it after 1-2 years beats a cheaper one with 4.")  # fmt: skip

    if gap == 0:
        structure = f"Your current {lakh_text(p.existing_health_cover_paise)} policy is enough."
    elif p.existing_health_cover_paise >= a.base_health_policy_paise:
        structure = (
            f"Keep your {lakh_text(p.existing_health_cover_paise)} policy and add a super "
            f"top-up of {lakh_text(gap)} with a {lakh_text(p.existing_health_cover_paise)} "
            "deductible: the cheapest way to fill the gap."
        )
    elif cover >= a.super_top_up_threshold_paise:
        base = lakh_text(a.base_health_policy_paise)
        top_up = lakh_text(cover - a.base_health_policy_paise)
        structure = (
            f"A {base} base policy plus a {top_up} super top-up (deductible {base}) "
            f"usually costs much less than one {lakh_text(cover)} policy."
        )
    else:
        kind = "family floater" if members > 1 else "individual"
        structure = f"One {lakh_text(cover)} {kind} policy."

    parents = PARENTS_BASE_BY_TIER[tier] if p.dependent_parents else None
    if parents:
        reasons.append(
            "Insure your parents on a SEPARATE senior-citizen policy: adding them to your "
            "floater raises everyone's premium and one big claim could use up the family's cover."
        )
    return HealthPlan(
        covers=_covered_people(p),
        family_cover_paise=cover,
        family_cover_display=lakh_text(cover),
        existing_personal_cover_paise=p.existing_health_cover_paise,
        gap_paise=gap,
        gap_display=lakh_text(gap) if gap else "₹0",
        structure=structure,
        parents_cover_paise=parents,
        parents_cover_display=lakh_text(parents) if parents else None,
        reasons=reasons,
    )


def plan_motor(p: ProfileIn, a: Assumptions = DEFAULT) -> list[MotorPlan]:
    plans = []
    legal = "Third-party cover is required by law for every vehicle on the road."
    if p.owns_car:
        addons = ["Roadside assistance"]
        reasons = [legal, "Comprehensive cover also pays to repair your own car."]
        if p.car_age_years <= a.zero_dep_max_car_age:
            addons.insert(0, "Zero depreciation")
            reasons.append("Your car is young enough for zero depreciation, which avoids "
                           "deductions of up to 50% on plastic and rubber parts.")  # fmt: skip
        if p.car_age_years > 10:
            reasons.append("For an old car of low value, own-damage cover may cost more than it "
                           "can pay out; compare third-party only.")  # fmt: skip
        plans.append(
            MotorPlan(
                vehicle="car", recommended_plan="comprehensive", addons=addons, reasons=reasons
            )
        )
    if p.owns_bike:
        if p.bike_age_years <= 3:
            plans.append(
                MotorPlan(
                    vehicle="bike",
                    recommended_plan="comprehensive",
                    addons=[],
                    reasons=[legal, "A newer bike is worth protecting against theft and damage."],
                )
            )
        else:
            plans.append(
                MotorPlan(
                    vehicle="bike",
                    recommended_plan="third_party",
                    addons=[],
                    reasons=[legal, "For an older bike, third-party (the legal minimum) is often "
                                    "enough; add own-damage if repairs would hurt your budget."],
                )
            )  # fmt: skip
    return plans


def plan_emergency_fund(p: ProfileIn, a: Assumptions = DEFAULT) -> EmergencyFund:
    target = p.monthly_expenses_paise * a.emergency_fund_months
    on_track = p.liquid_savings_paise >= target
    note = (
        "Good: your savings can absorb deductibles, co-payments or a job loss."
        if on_track
        else f"Build up {lakh_text(target - p.liquid_savings_paise)} more in easy-access savings: "
        "insurance pays for big shocks, but small ones come out of your pocket."
    )
    return EmergencyFund(
        target_paise=target,
        target_display=lakh_text(target),
        current_paise=p.liquid_savings_paise,
        on_track=on_track,
        note=note,
    )


def avoid_list(p: ProfileIn, life: LifePlan) -> list[str]:
    avoid = [
        "Endowment, money-back and ULIP plans that mix insurance with investment: they give "
        "too little cover for the premium. Buy pure term insurance and invest the difference.",
        "Return-of-premium term plans: they cost 2-3x more than a plain term plan.",
        "Relying only on your employer's health cover.",
    ]
    if not life.needed and not p.has_dependants:
        avoid.insert(0, "Buying life insurance just because someone is selling it: with no "
                        "dependants you don't need it yet.")  # fmt: skip
    if p.smoker or p.pre_existing_conditions:
        avoid.append("Hiding smoking or an existing illness on the proposal form: it is the "
                     "most common reason claims are rejected.")  # fmt: skip
    return avoid


def build_plan(p: ProfileIn, a: Assumptions = DEFAULT) -> CoveragePlan:
    """The complete plan, without product suggestions (those need catalogue-service)."""
    life = plan_life(p, a)
    health = plan_health(p, a)
    motor = plan_motor(p, a)
    fund = plan_emergency_fund(p, a)

    # Order matters: medical bills are the most common financial shock, so health comes
    # first; then protecting dependants; then the legal minimum for vehicles; then savings.
    # Each priority is a short action phrase that also reads well inside the headline.
    priorities = []
    if health.gap_paise:
        priorities.append(f"Add {health.gap_display} of health cover")
    if life.needed:
        priorities.append(
            f"Buy {life.recommended_display} of term life cover for {life.term_years} years"
        )
    if health.parents_cover_paise:
        priorities.append(
            f"Get your parents a separate {health.parents_cover_display} health policy"
        )
    if motor:
        priorities.append("Keep motor insurance active on every vehicle (required by law)")
    if not fund.on_track:
        priorities.append(f"Build an emergency fund of {fund.target_display}")

    headline = (
        f"Your first priority: {priorities[0][0].lower()}{priorities[0][1:]}."
        if priorities
        else "You are well covered. Review your plan once a year or after any big life change."
    )
    return CoveragePlan(
        headline=headline,
        priorities=priorities,
        life=life,
        health=health,
        motor=motor,
        emergency_fund=fund,
        avoid=avoid_list(p, life),
        suggestions=Suggestions(available=False, note="Not requested."),
        assumptions_version=ASSUMPTIONS_VERSION,
        created_at=utcnow(),
        disclaimer=DISCLAIMER,
    )
