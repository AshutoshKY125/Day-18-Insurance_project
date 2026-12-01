"""The rule book: what to look for in health and motor policies, and how to explain it.

Rules are DATA. Adding a rule never needs a change to the engine. Each rule has:
* ``triggers``: regexes, at least one of which must match a sentence;
* ``value``: which kind of number to extract (or None);
* ``requires_value``: only count a sentence that also contains that number, which stops
  generic sentences ("depreciation, wear and tear...") from being mistaken for the clause;
* ``good``: wording that means the clause is in the customer's FAVOUR ("no co-payment");
* ``severity`` (plus an optional ``escalate`` function) and plain-language texts.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from app.engine.values import ExtractedValue, ValueKind


class Severity(StrEnum):
    HIGH = "high"  # can cost you a lot of money or a rejected claim
    MEDIUM = "medium"  # worth knowing before you need to claim
    LOW = "low"  # minor
    GOOD = "good"  # in your favour


SEVERITY_ORDER = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2, Severity.GOOD: 3}


class Category(StrEnum):
    WAITING = "waiting_period"
    COST_SHARING = "cost_sharing"
    LIMITS = "limits"
    EXCLUSIONS = "exclusions"
    CLAIMS = "claims_process"
    RENEWAL = "renewal"
    BENEFITS = "benefits"


CATEGORY_LABELS = {
    Category.WAITING: "Waiting periods",
    Category.COST_SHARING: "What you pay yourself",
    Category.LIMITS: "Caps and limits",
    Category.EXCLUSIONS: "Not covered",
    Category.CLAIMS: "Claim rules and deadlines",
    Category.RENEWAL: "Renewal",
    Category.BENEFITS: "Benefits",
}

HEALTH, MOTOR = "health", "motor"


def _rx(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(p, re.IGNORECASE) for p in patterns)


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    policy_types: frozenset[str]
    category: Category
    severity: Severity
    triggers: tuple[re.Pattern[str], ...]
    explanation: str  # may contain {value}
    advice: str
    why_it_matters: str  # shown when the clause is NOT found
    value: ValueKind | None = None
    alt_value: ValueKind | None = None  # tried when ``value`` is absent (e.g. % or Rs cap)
    # Words appended to a value of that kind in the explanation, e.g. "1%" ->
    # "1% of the sum insured". The bare value stays in the API's ``value`` field.
    value_suffix: dict[ValueKind, str] = field(default_factory=dict)
    requires_value: bool = False
    terms: tuple[str, ...] = ()  # for ValueKind.LIST
    good: tuple[re.Pattern[str], ...] = ()
    good_title: str = ""
    good_explanation: str = ""
    section_hints: tuple[str, ...] = ()
    escalate: Callable[[ExtractedValue], Severity] | None = None
    expected: bool = False  # every policy of this type should state it -> report if absent
    examples: tuple[str, ...] = field(default=(), compare=False)


def _at_least(threshold: float, high: Severity = Severity.HIGH, low: Severity = Severity.MEDIUM):
    def decide(value: ExtractedValue) -> Severity:
        return high if (value.number or 0) >= threshold else low

    return decide


WAITING_SECTIONS = ("waiting",)
EXCLUSION_SECTIONS = ("exclusion",)
CLAIM_SECTIONS = ("claim",)

RULES: tuple[Rule, ...] = (
    # ------------------------------------------------------------------- health: waiting
    Rule(
        id="initial_waiting_period",
        title="Initial waiting period",
        policy_types=frozenset({HEALTH}),
        category=Category.WAITING,
        severity=Severity.MEDIUM,
        triggers=_rx(
            r"initial waiting period",
            r"within \S+(?: \(\d+\))? days from the (?:first )?policy (?:commencement|inception)",
            r"waiting period of \S+(?: \(\d+\))? days",
            r"first \S+(?: \(\d+\))? days (?:of|from|after)",
        ),
        value=ValueKind.DAYS,
        requires_value=True,
        explanation="For the first {value} after buying, only accidents are covered.",
        advice="Don't drop an old policy until the new one's initial waiting period is over.",
        why_it_matters="Tells you from when illnesses are covered at all.",
        section_hints=WAITING_SECTIONS,
        expected=True,
    ),
    Rule(
        id="ped_waiting_period",
        title="Waiting period for existing illnesses",
        policy_types=frozenset({HEALTH}),
        category=Category.WAITING,
        severity=Severity.MEDIUM,
        triggers=_rx(r"pre-?existing (?:disease|condition|illness|ailment)s?", r"\bPEDs?\b"),
        value=ValueKind.MONTHS,
        requires_value=True,
        escalate=_at_least(36),
        explanation="Illnesses you already have (diabetes, blood pressure, thyroid...) are "
        "not covered until {value} of continuous cover.",
        advice="Declare every existing condition honestly when buying; hiding one can void "
        "all future claims. If you have one, prefer plans with a shorter wait.",
        why_it_matters="Decides when conditions you already have start being covered.",
        section_hints=WAITING_SECTIONS,
        expected=True,
    ),
    Rule(
        id="specific_illness_waiting_period",
        title="Waiting period for listed treatments",
        policy_types=frozenset({HEALTH}),
        category=Category.WAITING,
        severity=Severity.MEDIUM,
        triggers=_rx(
            r"(?:specified|specific|listed|named) "
            r"(?:diseases?|illness(?:es)?|ailments?|conditions?)"
        ),
        value=ValueKind.MONTHS,
        requires_value=True,
        explanation="Common planned treatments (cataract, hernia, joint replacement...) "
        "wait {value} before they are covered.",
        advice="If you expect one of these treatments soon, check the list in the policy.",
        why_it_matters="Many common surgeries have their own, longer waiting period.",
        section_hints=WAITING_SECTIONS,
    ),
    Rule(
        id="maternity_waiting_period",
        title="Maternity waiting period",
        policy_types=frozenset({HEALTH}),
        category=Category.WAITING,
        severity=Severity.LOW,
        triggers=_rx(r"maternity"),
        value=ValueKind.MONTHS,
        requires_value=True,
        explanation="Pregnancy and delivery costs are covered only after {value}.",
        advice="Planning a family? Buy early: the wait usually runs 2-4 years.",
        why_it_matters="Maternity cover almost always has a long waiting period.",
        section_hints=WAITING_SECTIONS,
    ),
    Rule(
        id="moratorium_period",
        title="Moratorium period",
        policy_types=frozenset({HEALTH}),
        category=Category.RENEWAL,
        severity=Severity.GOOD,
        triggers=_rx(r"moratorium"),
        value=ValueKind.MONTHS,
        explanation="After {value} of continuous cover the insurer can no longer reject a "
        "claim for non-disclosure, except for proven fraud.",
        advice="Keep renewing on time without breaks to reach this protection.",
        why_it_matters="Protects long-standing customers from claim rejections.",
    ),
    # ------------------------------------------------------------ health: cost sharing
    Rule(
        id="copayment",
        title="Co-payment",
        policy_types=frozenset({HEALTH}),
        category=Category.COST_SHARING,
        severity=Severity.MEDIUM,
        triggers=_rx(r"co-?pay(?:ment)?"),
        value=ValueKind.PERCENT,
        requires_value=True,
        escalate=_at_least(20),
        explanation="You pay {value} of every claim yourself, every time.",
        advice="On a Rs 5 lakh hospital bill, even 20% co-pay means Rs 1 lakh from your "
        "pocket. Compare with plans that have no co-payment.",
        why_it_matters="A co-payment silently cuts every claim by a fixed share.",
        good=_rx(
            r"\bno co-?pay(?:ment)?\b",
            r"co-?pay(?:ment)? (?:is |shall be )?(?:not applicable|nil)",
        ),
        good_title="No co-payment",
        good_explanation="The insurer pays the full admissible claim; you don't share it.",
    ),
    Rule(
        id="aggregate_deductible",
        title="Deductible (you pay first)",
        policy_types=frozenset({HEALTH}),
        category=Category.COST_SHARING,
        severity=Severity.HIGH,
        triggers=_rx(r"(?:aggregate )?deductible"),
        value=ValueKind.RUPEES,
        requires_value=True,
        explanation="Each year you pay the first {value} of hospital bills yourself; the "
        "policy pays only above that.",
        advice="This is a top-up/super top-up feature. Make sure another policy (or your "
        "savings) covers the deductible amount.",
        why_it_matters="A deductible means small and medium claims are not paid at all.",
    ),
    # ------------------------------------------------------------------- health: limits
    Rule(
        id="room_rent_limit",
        title="Room rent limit",
        policy_types=frozenset({HEALTH}),
        category=Category.LIMITS,
        severity=Severity.HIGH,
        triggers=_rx(r"room (?:rent|charges?|category)"),
        value=ValueKind.PERCENT,
        alt_value=ValueKind.RUPEES,
        value_suffix={ValueKind.PERCENT: " of the sum insured"},
        requires_value=True,
        explanation="The hospital room is covered only up to {value} per day. Choose a "
        "costlier room and the insurer cuts the WHOLE bill in proportion.",
        advice="Ask the hospital for a room within your limit, or prefer plans with no "
        "room-rent cap.",
        why_it_matters="Room limits are the most common reason claims are paid only partly.",
        good=_rx(
            r"no (?:capping|cap|limit|restriction|sub-?limit)s? on room",
            r"any room(?: category)?",
        ),
        good_title="No room rent limit",
        good_explanation="You can choose any room without your claim being reduced.",
        expected=True,
    ),
    Rule(
        id="room_category_limit",
        title="Room type restricted",
        policy_types=frozenset({HEALTH}),
        category=Category.LIMITS,
        severity=Severity.MEDIUM,
        triggers=_rx(
            r"single private (?:a\.?c\.? )?room",
            r"(?:twin|shared|general) (?:sharing )?(?:room|ward)",
        ),
        explanation="Only a specific room type is covered. A suite or deluxe room can reduce "
        "your whole claim in proportion.",
        advice="Ask for the eligible room type at admission.",
        why_it_matters="A room-type limit works like a room-rent cap.",
    ),
    Rule(
        id="proportionate_deduction",
        title="Proportionate deduction",
        policy_types=frozenset({HEALTH}),
        category=Category.LIMITS,
        severity=Severity.HIGH,
        triggers=_rx(r"proportionate(?:ly)? (?:deduction|basis)", r"\bproportionately\b"),
        explanation="If your room costs more than allowed, not just the room but doctor "
        "fees, tests and other charges are reduced in the same ratio.",
        advice="Example: 50% over the room limit can mean roughly a third of the whole "
        "bill is not paid. Stay within the eligible room category.",
        why_it_matters="Turns a small room-rent difference into a large claim cut.",
    ),
    Rule(
        id="disease_sub_limits",
        title="Treatment caps (sub-limits)",
        policy_types=frozenset({HEALTH}),
        category=Category.LIMITS,
        severity=Severity.MEDIUM,
        triggers=_rx(
            r"(?:cataract|knee|joint replacement|hernia|hysterectomy|kidney stone|"
            r"modern treatment)s?[^.]{0,80}(?:limited to|capped at|maximum of|up to|sub-?limit)",
            r"sub-?limit",
        ),
        value=ValueKind.RUPEES,
        requires_value=True,
        explanation="Some treatments are paid only up to {value}, whatever your total cover.",
        advice="Cataract and joint surgery are common in later life; check whether the "
        "cap matches real costs in your city.",
        why_it_matters="Caps on specific treatments make a big sum insured smaller in practice.",
    ),
    # --------------------------------------------------------------- health: exclusions
    Rule(
        id="permanent_exclusions",
        title="Treatments never covered",
        policy_types=frozenset({HEALTH}),
        category=Category.EXCLUSIONS,
        severity=Severity.MEDIUM,
        triggers=_rx(r"not (?:be )?liable", r"shall be excluded", r"permanent(?:ly)? exclu"),
        value=ValueKind.LIST,
        requires_value=True,
        terms=(
            "cosmetic",
            "obesity",
            "infertility",
            "self-inflicted",
            "adventure sports",
            "hazardous",
            "alcohol",
            "war",
            "dental",
            "spectacles",
        ),
        explanation="Never covered: {value}.",
        advice="If any of these matter to you, look for a plan or add-on that covers them.",
        why_it_matters="Permanent exclusions are never covered, however long you renew.",
        section_hints=EXCLUSION_SECTIONS,
    ),
    # ---------------------------------------------------------------- health: benefits
    Rule(
        id="restoration_benefit",
        title="Cover refill (restoration)",
        policy_types=frozenset({HEALTH}),
        category=Category.BENEFITS,
        severity=Severity.GOOD,
        triggers=_rx(r"restor(?:e|ation)[^.]{0,60}sum insured", r"restoration benefit"),
        explanation="If you use up your cover, it is refilled for another illness in the "
        "same year.",
        advice="Check whether the refill also applies to the same illness; often it doesn't.",
        why_it_matters="Protects a family when one big claim exhausts the cover.",
    ),
    Rule(
        id="cumulative_bonus",
        title="No-claim bonus",
        policy_types=frozenset({HEALTH}),
        category=Category.BENEFITS,
        severity=Severity.GOOD,
        triggers=_rx(r"(?:cumulative|no[- ]claim) bonus"),
        value=ValueKind.PERCENT,
        value_suffix={ValueKind.PERCENT: " of the sum insured"},
        requires_value=True,
        explanation="Each claim-free year adds {value} as extra cover at no extra cost.",
        advice="A claim usually reduces the bonus, so small bills may be better paid yourself.",
        why_it_matters="Grows your cover over time without raising the premium.",
    ),
    # ---------------------------------------------------------------- health: renewal
    Rule(
        id="renewal_age_limit",
        title="Renewal stops at an age",
        policy_types=frozenset({HEALTH}),
        category=Category.RENEWAL,
        severity=Severity.HIGH,
        # Legal sentences put many words between "renewal" and "age" (a 80-char window
        # missed "Renewal ... once the eldest Insured Person attains the age of 80 years").
        triggers=_rx(r"renew(?:al|able)?[^.]{0,160}?\bage\b"),
        value=ValueKind.AGE,
        requires_value=True,
        explanation="The policy cannot be renewed beyond {value}, which is exactly when "
        "health cover is hardest to buy.",
        advice="Prefer lifelong-renewable plans. IRDAI rules require lifelong renewability "
        "for most new health products.",
        why_it_matters="Tells you whether you can keep this cover in old age.",
        good=_rx(r"renewable for life", r"lifelong renew"),
        good_title="Lifelong renewal",
        good_explanation="You can keep renewing this policy at any age.",
        expected=True,
    ),
    # ------------------------------------------------------------- both: claim process
    Rule(
        id="claim_intimation_deadline",
        title="Deadline to inform the insurer",
        policy_types=frozenset({HEALTH, MOTOR}),
        category=Category.CLAIMS,
        severity=Severity.MEDIUM,
        triggers=_rx(
            r"(?:intimat|notif|notice|inform|report)\w*[^.]{0,160}?within",
            r"within[^.]{0,40}hours[^.]{0,80}(?:intimat|notif|notice|inform|report)",
        ),
        value=ValueKind.HOURS,
        requires_value=True,
        explanation="You must inform the insurer within {value}. Late intimation is a "
        "common reason for rejected claims.",
        advice="Save the insurer's claim number and email in your phone today.",
        why_it_matters="Missing the notification deadline can get a valid claim rejected.",
        section_hints=CLAIM_SECTIONS,
        expected=True,
    ),
    Rule(
        id="claim_documents_deadline",
        title="Deadline to submit documents",
        policy_types=frozenset({HEALTH, MOTOR}),
        category=Category.CLAIMS,
        severity=Severity.MEDIUM,
        triggers=_rx(r"(?:documents?|claim form|bills)[^.]{0,80}within"),
        value=ValueKind.DAYS,
        requires_value=True,
        explanation="Claim documents must reach the insurer within {value}.",
        advice="Keep original bills, discharge summary and reports together after any "
        "hospital stay or accident.",
        why_it_matters="Late paperwork can delay or void a reimbursement claim.",
        section_hints=CLAIM_SECTIONS,
        expected=True,
    ),
    # ------------------------------------------------------------- motor: cost sharing
    Rule(
        id="compulsory_deductible",
        title="Compulsory deductible",
        policy_types=frozenset({MOTOR}),
        category=Category.COST_SHARING,
        severity=Severity.MEDIUM,
        triggers=_rx(r"compulsory (?:deductible|excess) of"),
        value=ValueKind.RUPEES,
        requires_value=True,
        explanation="You pay the first {value} of every own-damage claim.",
        advice="For small dents it may be cheaper to pay yourself and keep your no-claim bonus.",
        why_it_matters="Every own-damage claim is reduced by this fixed amount.",
        expected=True,
    ),
    Rule(
        id="voluntary_deductible",
        title="Voluntary deductible",
        policy_types=frozenset({MOTOR}),
        category=Category.COST_SHARING,
        severity=Severity.MEDIUM,
        triggers=_rx(r"voluntary (?:deductible|excess)"),
        value=ValueKind.RUPEES,
        requires_value=True,
        explanation="You agreed to pay an extra {value} per claim in exchange for a lower premium.",
        advice="Only choose a voluntary deductible you could comfortably pay tomorrow.",
        why_it_matters="Adds to the compulsory deductible on every claim.",
    ),
    Rule(
        id="parts_depreciation",
        title="Depreciation on replaced parts",
        policy_types=frozenset({MOTOR}),
        category=Category.COST_SHARING,
        severity=Severity.HIGH,
        triggers=_rx(r"depreciation (?:at the rate of|of|@)", r"\d+\s*%\s*depreciation"),
        value=ValueKind.PERCENT,
        requires_value=True,
        explanation="For plastic, rubber and fibre parts, batteries and tyres you are paid "
        "only after deducting {value} depreciation.",
        advice="A zero-depreciation add-on removes this deduction; worth it for cars under "
        "5 years old.",
        why_it_matters="Depreciation is the biggest gap between repair bills and claim payouts.",
        expected=True,
    ),
    Rule(
        id="zero_dep_claim_limit",
        title="Zero-depreciation claim limit",
        policy_types=frozenset({MOTOR}),
        category=Category.LIMITS,
        severity=Severity.MEDIUM,
        triggers=_rx(r"(?:nil|zero)[- ]dep(?:reciation)?"),
        value=ValueKind.COUNT,
        requires_value=True,
        explanation="The zero-depreciation benefit works for only {value} per year; after "
        "that, normal depreciation applies.",
        advice="Save the zero-dep benefit for bigger repairs.",
        why_it_matters="Zero-dep cover is often limited to a few claims a year.",
    ),
    Rule(
        id="ncb_forfeiture",
        title="No-claim bonus lost if renewed late",
        policy_types=frozenset({MOTOR}),
        category=Category.RENEWAL,
        severity=Severity.MEDIUM,
        triggers=_rx(r"no[- ]claim bonus[^.]{0,80}(?:forfeit|lapse|lost)"),
        value=ValueKind.DAYS,
        requires_value=True,
        explanation="Renew within {value} of expiry or lose your no-claim bonus discount.",
        advice="Set a reminder a month before expiry.",
        why_it_matters="Years of accumulated discount can disappear with one late renewal.",
    ),
    Rule(
        id="total_loss_threshold",
        title="When the vehicle is written off",
        policy_types=frozenset({MOTOR}),
        category=Category.LIMITS,
        severity=Severity.LOW,
        triggers=_rx(r"(?:constructive )?total loss"),
        value=ValueKind.PERCENT,
        value_suffix={ValueKind.PERCENT: " of the IDV"},
        requires_value=True,
        explanation="If repairs cost more than {value}, the vehicle is treated as a total "
        "loss and you get the IDV, not a repair.",
        advice="Declare a realistic IDV: a low IDV lowers the premium but also this payout.",
        why_it_matters="Decides when you get money instead of a repaired vehicle.",
    ),
    Rule(
        id="towing_limit",
        title="Towing charges cap",
        policy_types=frozenset({MOTOR}),
        category=Category.LIMITS,
        severity=Severity.LOW,
        triggers=_rx(r"towing"),
        value=ValueKind.RUPEES,
        requires_value=True,
        explanation="Towing after an accident is paid only up to {value}.",
        advice="Roadside-assistance add-ons usually include free towing.",
        why_it_matters="Long-distance towing can cost more than the cap.",
    ),
    # --------------------------------------------------------------- motor: exclusions
    Rule(
        id="consequential_damage_exclusion",
        title="Engine damage from water not covered",
        policy_types=frozenset({MOTOR}),
        category=Category.EXCLUSIONS,
        severity=Severity.HIGH,
        triggers=_rx(
            r"consequential (?:loss|damage)",
            r"hydrostatic",
            r"water ingress",
            # "engine ... flood water ... not covered" (exclusion wording required, so an
            # engine-protection add-on that DOES cover water damage is not misreported)
            r"engine[^.]{0,60}(?:flood|water)[^.]{0,60}(?:not covered|excluded|not payable)",
        ),
        explanation="Engine damage from driving through water, and other knock-on damage, "
        "is not covered.",
        advice="In flood-prone cities an engine-protection add-on is worth considering.",
        why_it_matters="Engine repairs after waterlogging are among the costliest claims.",
        section_hints=EXCLUSION_SECTIONS,
    ),
    Rule(
        id="drunk_or_unlicensed_exclusion",
        title="Drunk or unlicensed driving voids the claim",
        policy_types=frozenset({MOTOR}),
        category=Category.EXCLUSIONS,
        severity=Severity.MEDIUM,
        triggers=_rx(r"influence of (?:alcohol|intoxicat|drugs)", r"valid driving licen[cs]e"),
        explanation="No claim is paid if the driver was drunk or did not hold a valid licence.",
        advice="Never let someone without a valid licence drive your vehicle.",
        why_it_matters="These are absolute exclusions: the whole claim is rejected.",
        section_hints=EXCLUSION_SECTIONS,
    ),
    Rule(
        id="electrical_accessories",
        title="Accessories covered only if declared",
        policy_types=frozenset({MOTOR}),
        category=Category.EXCLUSIONS,
        severity=Severity.MEDIUM,
        triggers=_rx(r"electrical (?:and electronic )?accessories"),
        explanation="Music systems, fitted lights and other accessories are covered only "
        "if they are declared and paid for.",
        advice="List costly fitted accessories when buying or renewing.",
        why_it_matters="Undeclared accessories are not paid for in a claim.",
    ),
    Rule(
        id="personal_belongings_exclusion",
        title="Belongings in the vehicle not covered",
        policy_types=frozenset({MOTOR}),
        category=Category.EXCLUSIONS,
        severity=Severity.LOW,
        triggers=_rx(r"personal belongings"),
        explanation="Laptops, phones and bags kept in the vehicle are not covered.",
        advice="A personal-belongings add-on or home contents cover can fill this gap.",
        why_it_matters="Theft from a car is not the same as theft of the car.",
        section_hints=EXCLUSION_SECTIONS,
    ),
)

RULES_BY_ID: dict[str, Rule] = {rule.id: rule for rule in RULES}
assert len(RULES_BY_ID) == len(RULES), "duplicate rule id"  # noqa: S101 - import-time guard
