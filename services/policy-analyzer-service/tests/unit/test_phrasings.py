"""Regression set of phrasings that are NOT in the sample generator.

These were first used as a held-out probe (score: 7/15 before rule improvements, 15/15
after). Because the rules were then improved using them, they are no longer truly
held out. They now guard against regressions. A real held-out set needs fresh wordings.
"""

import pytest

from app.engine.extractor import RuleBasedExtractor
from app.engine.text import segment

CASES = [
    ("health", "Co-pay: 15% on all claims for insured persons above 60 years.", "copayment", "15%"),
    ("health", "Room rent is capped at Rs. 5,000 per day.", "room_rent_limit", "₹5,000"),
    ("health", "Single private AC room is payable.", "room_category_limit", None),
    (
        "health",
        "Pre-existing diseases are covered after 3 years of continuous coverage.",
        "ped_waiting_period",
        "36 months",
    ),
    ("health", "PED waiting period: 2 years.", "ped_waiting_period", "24 months"),
    (
        "health",
        "A waiting period of 30 days applies to all illnesses except accidents.",
        "initial_waiting_period",
        "30 days",
    ),
    (
        "health",
        "Claims must be intimated to the TPA within 24 hours of emergency admission.",
        "claim_intimation_deadline",
        "24 hours",
    ),
    (
        "health",
        "Reimbursement documents must be sent within 30 days of discharge.",
        "claim_documents_deadline",
        "30 days",
    ),
    (
        "health",
        "Cataract treatment is subject to a sub-limit of Rs. 25,000 per eye.",
        "disease_sub_limits",
        "₹25,000",
    ),
    ("health", "The policy offers lifelong renewability.", "renewal_age_limit", "good"),
    (
        "health",
        "Maternity benefit is available after 9 months waiting period.",
        "maternity_waiting_period",
        "9 months",
    ),
    (
        "motor",
        "Compulsory excess of Rs. 1,000 applies per claim.",
        "compulsory_deductible",
        "₹1,000",
    ),
    ("motor", "Plastic parts are subject to 50% depreciation.", "parts_depreciation", "50%"),
    (
        "motor",
        "Report the accident to us within 48 hours.",
        "claim_intimation_deadline",
        "48 hours",
    ),
    (
        "motor",
        "Damage to the engine due to driving in flood water is not covered.",
        "consequential_damage_exclusion",
        None,
    ),
]


@pytest.mark.parametrize(("policy_type", "sentence", "rule_id", "expected"), CASES)
def test_phrasing(policy_type, sentence, rule_id, expected):
    found = {f.rule.id: f for f in RuleBasedExtractor().extract(segment([sentence]), policy_type)}
    assert rule_id in found, f"{rule_id} not found in: {sentence}"
    finding = found[rule_id]
    if expected == "good":
        assert finding.favourable
    elif expected is not None:
        assert finding.value is not None
        assert finding.value.display == expected


def test_engine_protection_addon_is_not_misread_as_exclusion():
    sentence = "The engine protection add-on covers damage caused by water entering the engine."
    found = {f.rule.id for f in RuleBasedExtractor().extract(segment([sentence]), "motor")}
    assert "consequential_damage_exclusion" not in found
