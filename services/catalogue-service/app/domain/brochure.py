"""Policy brochures generated from a product's structured data (ADR 0018).

A brochure is built from the product's stored features plus a few extra realistic details
(OPD, sub-limits, extra add-ons...) that are DERIVED deterministically from the product slug.
Same product in, same brochure out, so brochure text can never contradict the facts that
search uses to check requirements. Every line records the fact keys it states, which lets
search quote the exact line behind each "why this matches" reason.
"""

import hashlib
import json
import random
from dataclasses import dataclass, field
from typing import Any

from app.domain.enums import ADDON_LABELS, RIDER_LABELS, RoomRent
from app.domain.features import HealthFeatures, MotorFeatures, ProductFeatures, TermFeatures
from insurewise_common.money import format_inr

RUPEE = 100  # paise per rupee

#: Motor add-ons beyond the four the quote engine prices. Offered (or not) per product.
EXTRA_MOTOR_ADDONS = {
    "key_replacement": "Key replacement (lost or stolen keys, including locks)",
    "tyre_protection": "Tyre protection (accidental tyre and tube damage)",
    "return_to_invoice": "Return to invoice (total loss paid at the original invoice value)",
    "ncb_protector": "NCB protector (keep your no-claim bonus after one claim)",
}


@dataclass
class BrochureLine:
    text: str
    keys: tuple[str, ...] = ()


@dataclass
class BrochureSection:
    title: str
    lines: list[BrochureLine] = field(default_factory=list)

    def add(self, text: str, *keys: str) -> None:
        self.lines.append(BrochureLine(text, keys))


@dataclass
class Brochure:
    facts: dict[str, Any]
    sections: list[BrochureSection]

    def content_hash(self) -> str:
        payload = json.dumps(
            {
                "facts": self.facts,
                "sections": [[s.title, [ln.text for ln in s.lines]] for s in self.sections],
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:16]


def _rng(slug: str) -> random.Random:
    """A random generator seeded by the slug: stable across runs and machines."""
    seed = int(hashlib.sha256(slug.encode()).hexdigest()[:12], 16)
    return random.Random(seed)  # noqa: S311 - repeatable demo content, not security


def _months(value: int) -> str:
    if value == 0:
        return "no waiting period"
    if value % 12 == 0:
        years = value // 12
        return f"{years} year{'s' if years > 1 else ''}"
    return f"{value} months"


def build_brochure(
    *,
    slug: str,
    name: str,
    insurer: str,
    category: str,
    plan_type: str,
    features: ProductFeatures,
    min_cover_paise: int,
    max_cover_paise: int,
    min_entry_age: int | None,
    max_entry_age: int | None,
    description: str,
) -> Brochure:
    rng = _rng(slug)
    if isinstance(features, HealthFeatures):
        return _health(
            rng,
            name,
            insurer,
            plan_type,
            features,
            min_cover_paise,
            max_cover_paise,
            min_entry_age,
            max_entry_age,
            description,
        )
    if isinstance(features, MotorFeatures):
        return _motor(rng, name, insurer, category, plan_type, features, description)
    if not isinstance(features, TermFeatures):  # pragma: no cover - every category handled
        raise TypeError(f"unknown features type {type(features).__name__}")
    return _term(
        name,
        insurer,
        plan_type,
        features,
        min_cover_paise,
        max_cover_paise,
        min_entry_age,
        max_entry_age,
        description,
    )


# --------------------------------------------------------------------------------- health
def _health(
    rng,
    name,
    insurer,
    plan_type,
    f: HealthFeatures,
    min_cover,
    max_cover,
    min_age,
    max_age,
    description,
) -> Brochure:
    senior = plan_type == "senior_citizen"
    facts: dict[str, Any] = f.model_dump(mode="json")
    facts.update(
        {
            "opd_cover_paise": rng.choice([0, 0, 5_000, 10_000, 25_000]) * RUPEE,
            "cataract_limit_paise": rng.choice([0, 25_000, 40_000, 60_000]) * RUPEE,
            "day_care_procedures": rng.choice([140, 250, 540, 586]),
            "ayush_cover": rng.random() < 0.7,
            "annual_health_checkup": rng.random() < 0.6,
            "ambulance_cover_paise": rng.choice([2_000, 3_000, 5_000]) * RUPEE,
            "maternity_waiting_months": rng.choice([24, 36, 48]) if f.maternity_cover else 0,
            "maternity_limit_paise": rng.choice([35_000, 50_000, 75_000]) * RUPEE
            if f.maternity_cover
            else 0,
            "modern_treatments": rng.random() < 0.8,
            "icu_no_limit": f.room_rent != RoomRent.ONE_PERCENT_OF_SI,
        }
    )
    s = []
    ov = BrochureSection("Overview")
    ov.add(f"{name} is a {plan_type.replace('_', ' ')} health insurance plan from {insurer}.")
    ov.add(description)
    if senior:
        ov.add("This plan is designed for senior citizens aged 60 and above.", "plan_type")
    s.append(ov)

    el = BrochureSection("Sum insured and eligibility")
    el.add(f"Sum insured options range from {format_inr(min_cover)} to {format_inr(max_cover)}.")
    if min_age is not None and max_age is not None:
        el.add(f"Entry age: {min_age} to {max_age} years, with lifelong renewal.")
    el.add(
        f"Covers up to {f.max_adults} adult(s) and {f.max_children} child(ren) on one policy.",
        "max_adults",
        "max_children",
    )
    s.append(el)

    ho = BrochureSection("Hospitalisation cover")
    room = {
        RoomRent.NO_LIMIT: "Room rent: no limit. Any room category, including suites, is covered.",
        RoomRent.SINGLE_PRIVATE_ROOM: "Room rent: covered up to a single private room.",
        RoomRent.ONE_PERCENT_OF_SI: "Room rent is capped at 1% of the sum insured per day; "
        "a costlier room reduces the whole claim proportionately.",
    }[f.room_rent]
    ho.add(room, "room_rent")
    ho.add(
        "ICU charges: covered in full, with no daily limit."
        if facts["icu_no_limit"]
        else "ICU charges are capped at 2% of the sum insured per day.",
        "icu_no_limit",
    )
    ho.add(
        f"Pre-hospitalisation expenses are covered for {f.pre_hospitalisation_days} days "
        f"and post-hospitalisation expenses for {f.post_hospitalisation_days} days.",
        "pre_hospitalisation_days",
        "post_hospitalisation_days",
    )
    ho.add(
        f"Road ambulance charges are covered up to {format_inr(facts['ambulance_cover_paise'])} "
        "per hospitalisation.",
        "ambulance_cover_paise",
    )
    ho.add(
        f"{facts['day_care_procedures']} day-care procedures that need less than 24 hours in "
        "hospital are covered.",
        "day_care_procedures",
    )
    ho.add(
        "Modern treatments such as robotic surgery and immunotherapy are covered up to the sum "
        "insured."
        if facts["modern_treatments"]
        else "Modern treatments such as robotic surgery are covered up to 50% of the sum insured.",
        "modern_treatments",
    )
    s.append(ho)

    wt = BrochureSection("Waiting periods")
    wt.add(
        f"Initial waiting period: {f.initial_waiting_days} days from the policy start, during "
        "which only accidents are covered."
        if f.initial_waiting_days
        else "There is no initial waiting period: illnesses are covered from day one.",
        "initial_waiting_days",
    )
    wt.add(
        f"Pre-existing diseases (such as diabetes or hypertension) are covered after "
        f"{_months(f.ped_waiting_months)} of continuous cover.",
        "ped_waiting_months",
    )
    wt.add(
        f"Specific illnesses and procedures (cataract, hernia, joint replacement, kidney stones) "
        f"have a waiting period of {_months(f.specific_illness_waiting_months)}.",
        "specific_illness_waiting_months",
    )
    s.append(wt)

    cp = BrochureSection("Co-payment and sub-limits")
    cp.add(
        "No co-payment applies to any claim, at any age."
        if f.copay_percent == 0
        else f"A co-payment of {f.copay_percent}% applies to every claim: you pay "
        f"{f.copay_percent}% of the admissible amount yourself.",
        "copay_percent",
    )
    cp.add(
        f"Cataract surgery is covered up to {format_inr(facts['cataract_limit_paise'])} per eye."
        if facts["cataract_limit_paise"]
        else "Cataract surgery is covered up to the sum insured, with no separate sub-limit.",
        "cataract_limit_paise",
    )
    s.append(cp)

    mt = BrochureSection("Maternity and newborn")
    if f.maternity_cover:
        mt.add(
            f"Maternity expenses, including normal and caesarean delivery, are covered up to "
            f"{format_inr(facts['maternity_limit_paise'])} after a waiting period of "
            f"{_months(facts['maternity_waiting_months'])}.",
            "maternity_cover",
            "maternity_limit_paise",
            "maternity_waiting_months",
        )
        mt.add(
            "Newborn baby cover starts from day one, up to the mother's sum insured.",
            "maternity_cover",
        )
    else:
        mt.add(
            "Maternity and childbirth expenses are not covered under this plan.", "maternity_cover"
        )
    s.append(mt)

    op = BrochureSection("OPD, wellness and AYUSH")
    op.add(
        f"Outpatient (OPD) consultations, tests and medicines are covered up to "
        f"{format_inr(facts['opd_cover_paise'])} per year."
        if facts["opd_cover_paise"]
        else "Outpatient (OPD) consultations and medicines are not covered.",
        "opd_cover_paise",
    )
    op.add(
        "AYUSH treatment (Ayurveda, Yoga, Unani, Siddha, Homeopathy) in a government-recognised "
        "hospital is covered up to the sum insured."
        if facts["ayush_cover"]
        else "AYUSH (Ayurveda, Homeopathy) treatment is not covered.",
        "ayush_cover",
    )
    op.add(
        "A free annual health check-up is included for every insured adult."
        if facts["annual_health_checkup"]
        else "Annual health check-ups are not included.",
        "annual_health_checkup",
    )
    s.append(op)

    bn = BrochureSection("Restoration and no-claim bonus")
    bn.add(
        "If the sum insured is used up during the year, it is restored once for another illness."
        if f.restoration
        else "The sum insured is not restored once it is used up in a year.",
        "restoration",
    )
    bn.add(
        f"Each claim-free year adds a no-claim bonus, up to {f.no_claim_bonus_percent}% of the "
        "base sum insured."
        if f.no_claim_bonus_percent
        else "There is no no-claim bonus on this plan.",
        "no_claim_bonus_percent",
    )
    s.append(bn)

    ex = BrochureSection("Exclusions")
    ex.add(
        "Not covered: cosmetic or plastic surgery (unless needed after an accident), "
        "infertility treatment, dental treatment unless caused by an accident, injuries from "
        "adventure sports, and self-inflicted injuries."
    )
    ex.add("Spectacles, contact lenses and hearing aids are not covered.")
    s.append(ex)

    cl = BrochureSection("Claims")
    cl.add(
        "Cashless treatment is available at network hospitals; inform us at least 48 hours "
        "before a planned admission and within 24 hours of an emergency admission."
    )
    cl.add("For reimbursement, submit the claim documents within 30 days of discharge.")
    s.append(cl)
    return Brochure(facts, s)


# ---------------------------------------------------------------------------------- motor
def _motor(rng, name, insurer, category, plan_type, f: MotorFeatures, description) -> Brochure:
    vehicle = "car" if category == "motor_car" else "two-wheeler"
    third_party = plan_type == "third_party"
    facts: dict[str, Any] = f.model_dump(mode="json")
    extras = [] if third_party else [k for k in EXTRA_MOTOR_ADDONS if rng.random() < 0.55]
    facts["all_addons"] = list(f.available_addons) + extras
    facts["max_ncb_percent"] = 0 if third_party else 50
    s = []
    ov = BrochureSection("Overview")
    ov.add(f"{name} is a {plan_type.replace('_', ' ')} {vehicle} insurance policy from {insurer}.")
    ov.add(description)
    s.append(ov)

    cv = BrochureSection("What is covered")
    if third_party:
        cv.add(
            "Covers your legal liability for injury, death or property damage to others, as "
            "required by the Motor Vehicles Act.",
            "plan_type",
        )
        cv.add(f"Damage to your own {vehicle} is NOT covered under this plan.", "plan_type")
    else:
        cv.add(
            f"Damage to your {vehicle} from accidents, fire, theft, floods, riots and other "
            "natural calamities is covered.",
            "plan_type",
        )
        if plan_type == "comprehensive":
            cv.add(
                "Third-party liability is included, as required by the Motor Vehicles Act.",
                "plan_type",
            )
        else:
            cv.add(
                "This own-damage policy needs a separate, valid third-party policy.", "plan_type"
            )
    cv.add(
        f"Personal accident cover for the owner-driver: {format_inr(f.owner_pa_cover_paise)}.",
        "owner_pa_cover_paise",
    )
    s.append(cv)

    ad = BrochureSection("Add-ons")
    if third_party:
        ad.add("Add-on covers are not available with a third-party-only policy.", "all_addons")
    else:
        labels = {
            **{k.value if hasattr(k, "value") else k: v for k, v in ADDON_LABELS.items()},
            **EXTRA_MOTOR_ADDONS,
        }
        for addon in facts["all_addons"]:
            ad.add(f"Available add-on: {labels[addon]}.", "all_addons", f"addon:{addon}")
        missing = [labels[a] for a in labels if a not in facts["all_addons"]]
        if missing:
            ad.add("Not offered with this policy: " + "; ".join(missing) + ".", "all_addons")
    s.append(ad)

    if not third_party:
        dp = BrochureSection("Depreciation")
        dp.add(
            "Without zero depreciation, claims deduct 50% on rubber, plastic and fibre parts, "
            "30% on fibreglass, and 0-50% on metal parts depending on vehicle age."
        )
        if "zero_depreciation" in facts["all_addons"]:
            dp.add(
                "With the zero depreciation add-on, replaced parts are paid in full with no "
                "depreciation deduction, for vehicles up to 5 years old.",
                "addon:zero_depreciation",
            )
        s.append(dp)

        dd = BrochureSection("Deductibles and no-claim bonus")
        dd.add(
            f"A compulsory deductible of {format_inr(f.compulsory_deductible_paise)} applies to "
            "every own-damage claim.",
            "compulsory_deductible_paise",
        )
        dd.add(
            "The no-claim bonus grows from 20% to a maximum of 50% of the own-damage premium "
            "after five claim-free years.",
            "max_ncb_percent",
        )
        s.append(dd)

    ex = BrochureSection("Exclusions")
    ex.add(
        "Not covered: driving without a valid licence or under the influence of alcohol or "
        "drugs, normal wear and tear, mechanical or electrical breakdown, and use outside the "
        "permitted purpose."
    )
    s.append(ex)

    cl = BrochureSection("Claims")
    cl.add(
        f"Report a claim within {f.claim_intimation_hours} hours of the incident.",
        "claim_intimation_hours",
    )
    cl.add(
        "Cashless repairs are available at network garages."
        if f.cashless_claims
        else "Repairs are settled by reimbursement; cashless garages are not available.",
        "cashless_claims",
    )
    s.append(cl)
    return Brochure(facts, s)


# ----------------------------------------------------------------------------------- term
def _term(
    name, insurer, plan_type, f: TermFeatures, min_cover, max_cover, min_age, max_age, description
) -> Brochure:
    facts: dict[str, Any] = f.model_dump(mode="json")
    s = []
    ov = BrochureSection("Overview")
    ov.add(f"{name} is a {plan_type.replace('_', ' ')} life insurance plan from {insurer}.")
    ov.add(description)
    s.append(ov)
    cv = BrochureSection("Cover and term")
    cv.add(
        f"Life cover from {format_inr(min_cover)} to {format_inr(max_cover)}, paid to your "
        f"nominee if you die during the policy term."
    )
    if min_age is not None and max_age is not None:
        cv.add(
            f"Entry age {min_age} to {max_age} years; cover can continue up to age "
            f"{f.max_maturity_age}.",
            "max_maturity_age",
        )
    cv.add(
        "All premiums paid are returned if you survive the policy term."
        if f.return_of_premium
        else "No money is returned if you survive the term: this is pure protection.",
        "return_of_premium",
    )
    s.append(cv)
    rd = BrochureSection("Riders and payout options")
    rd.add(
        "Optional riders: " + (", ".join(RIDER_LABELS[r] for r in f.riders) or "none") + ".",
        "riders",
    )
    rd.add(
        "Payout options: " + ", ".join(p.replace("_", " ") for p in facts["payout_options"]) + ".",
        "payout_options",
    )
    s.append(rd)
    ex = BrochureSection("Exclusions")
    ex.add(
        "Suicide within 12 months of the policy start is excluded; 80% of premiums paid are "
        "returned to the nominee in that case."
    )
    s.append(ex)
    return Brochure(facts, s)
