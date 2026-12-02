"""The requirement catalogue: every benefit the search understands, and how to check it.

A requirement is checked against a brochure's structured ``facts`` (never against free text),
so "has no co-pay" is a fact, not a guess. ``evidence_keys`` name the brochure lines that
prove the answer either way; the search quotes those exact lines.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Facts = dict[str, Any]

SHORT_PED_WAIT_MONTHS = 24
SHORT_INITIAL_WAIT_DAYS = 30


@dataclass(frozen=True, slots=True)
class Requirement:
    key: str
    label: str
    category: str  # health | motor | term_life
    patterns: tuple[str, ...]
    check: Callable[[Facts], bool]
    evidence_keys: tuple[str, ...]

    def mentioned_in(self, text: str) -> bool:
        return any(re.search(p, text) for p in self.patterns)


def _addon(name: str) -> Callable[[Facts], bool]:
    return lambda f: name in f.get("all_addons", [])


def _rider(name: str) -> Callable[[Facts], bool]:
    return lambda f: name in f.get("riders", [])


REQUIREMENTS: tuple[Requirement, ...] = (
    # ------------------------------------------------------------------ health
    Requirement(
        "no_copay",
        "No co-payment",
        "health",
        (r"\bno\s*co-?\s*pay", r"\bzero\s*co-?\s*pay", r"without\s*co-?\s*pay"),
        lambda f: f.get("copay_percent", 100) == 0,
        ("copay_percent",),
    ),
    Requirement(
        "short_waiting",
        "Short waiting periods (PED wait 2 years or less)",
        "health",
        (r"short(er)?\s*waiting", r"less\s*waiting", r"low\s*waiting", r"quick\s*cover"),
        lambda f: (
            f.get("ped_waiting_months", 99) <= SHORT_PED_WAIT_MONTHS
            and f.get("initial_waiting_days", 99) <= SHORT_INITIAL_WAIT_DAYS
        ),
        ("ped_waiting_months", "initial_waiting_days"),
    ),
    Requirement(
        "no_room_rent_limit",
        "No room-rent cap",
        "health",
        (r"no\s*room\s*rent", r"room\s*rent\s*(cap|limit)", r"any\s*room"),
        lambda f: f.get("room_rent") == "no_limit",
        ("room_rent",),
    ),
    Requirement(
        "maternity",
        "Maternity cover",
        "health",
        (r"maternity", r"pregnan", r"delivery", r"newborn"),
        lambda f: bool(f.get("maternity_cover")),
        ("maternity_cover", "maternity_waiting_months", "maternity_limit_paise"),
    ),
    Requirement(
        "opd",
        "OPD (outpatient) cover",
        "health",
        (r"\bopd\b", r"out-?\s*patient", r"doctor\s*visits?", r"consultation"),
        lambda f: f.get("opd_cover_paise", 0) > 0,
        ("opd_cover_paise",),
    ),
    Requirement(
        "restoration",
        "Sum-insured restoration",
        "health",
        (r"restor", r"refill", r"recharge"),
        lambda f: bool(f.get("restoration")),
        ("restoration",),
    ),
    Requirement(
        "ayush",
        "AYUSH treatment",
        "health",
        (r"ayush", r"ayurved", r"homeopath"),
        lambda f: bool(f.get("ayush_cover")),
        ("ayush_cover",),
    ),
    Requirement(
        "health_checkup",
        "Annual health check-up",
        "health",
        (r"check-?\s*up", r"health\s*check"),
        lambda f: bool(f.get("annual_health_checkup")),
        ("annual_health_checkup",),
    ),
    # ------------------------------------------------------------------- motor
    Requirement(
        "zero_dep",
        "Zero-depreciation add-on",
        "motor",
        (r"zero\s*dep", r"nil\s*dep", r"bumper\s*to\s*bumper"),
        _addon("zero_depreciation"),
        ("addon:zero_depreciation",),
    ),
    Requirement(
        "engine_protection",
        "Engine protection add-on",
        "motor",
        (r"engine", r"flood", r"water\s*damage"),
        _addon("engine_protection"),
        ("addon:engine_protection",),
    ),
    Requirement(
        "roadside_assistance",
        "Roadside assistance",
        "motor",
        (r"roadside", r"towing", r"breakdown"),
        _addon("roadside_assistance"),
        ("addon:roadside_assistance",),
    ),
    Requirement(
        "consumables",
        "Consumables cover",
        "motor",
        (r"consumable",),
        _addon("consumables"),
        ("addon:consumables",),
    ),
    Requirement(
        "key_replacement",
        "Key replacement",
        "motor",
        (r"\bkeys?\b",),
        _addon("key_replacement"),
        ("addon:key_replacement",),
    ),
    Requirement(
        "tyre_protection",
        "Tyre protection",
        "motor",
        (r"tyre", r"tire"),
        _addon("tyre_protection"),
        ("addon:tyre_protection",),
    ),
    Requirement(
        "return_to_invoice",
        "Return to invoice",
        "motor",
        (r"return\s*to\s*invoice", r"\brti\b", r"invoice\s*value"),
        _addon("return_to_invoice"),
        ("addon:return_to_invoice",),
    ),
    Requirement(
        "ncb_protector",
        "NCB protector",
        "motor",
        (r"ncb\s*protect", r"no\s*claim\s*bonus\s*protect"),
        _addon("ncb_protector"),
        ("addon:ncb_protector",),
    ),
    Requirement(
        "cashless",
        "Cashless claims",
        "motor",
        (r"cashless",),
        lambda f: bool(f.get("cashless_claims")),
        ("cashless_claims",),
    ),
    # --------------------------------------------------------------- term life
    Requirement(
        "return_of_premium",
        "Return of premium",
        "term_life",
        (r"return\s*of\s*premium", r"\brop\b", r"money\s*back", r"premium\s*back"),
        lambda f: bool(f.get("return_of_premium")),
        ("return_of_premium",),
    ),
    Requirement(
        "critical_illness",
        "Critical-illness rider",
        "term_life",
        (r"critical\s*illness", r"cancer", r"heart\s*attack"),
        _rider("critical_illness"),
        ("riders",),
    ),
    Requirement(
        "accidental_death",
        "Accidental-death rider",
        "term_life",
        (r"accident",),
        _rider("accidental_death"),
        ("riders",),
    ),
    Requirement(
        "waiver_of_premium",
        "Waiver-of-premium rider",
        "term_life",
        (r"waiver",),
        _rider("waiver_of_premium"),
        ("riders",),
    ),
    Requirement(
        "monthly_income",
        "Monthly income payout",
        "term_life",
        (r"monthly\s*income", r"monthly\s*payout", r"income\s*payout"),
        lambda f: bool(
            {"monthly_income", "lump_sum_plus_income"} & set(f.get("payout_options", []))
        ),
        ("payout_options",),
    ),
)

BY_KEY: dict[str, Requirement] = {r.key: r for r in REQUIREMENTS}

CATEGORY_GROUP = {
    "health": "health",
    "motor_car": "motor",
    "motor_bike": "motor",
    "term_life": "term_life",
}


def applies_to(requirement: Requirement, product_category: str) -> bool:
    """Does this requirement make sense for a product of this catalogue category?"""
    return CATEGORY_GROUP.get(product_category) == requirement.category
