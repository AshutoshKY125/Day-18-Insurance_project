"""Engine behaviour: rule resolution, severity, policy-type detection, and ACCURACY.

``test_accuracy_on_samples`` is the measurement promised in ADR 0004: it fails if
precision, recall or value accuracy on the 10 sample policies drop below the bar.
"""

import pytest

from app.engine.extractor import RuleBasedExtractor, detect_policy_type, missing_expected
from app.engine.rules import RULES, Severity
from app.engine.text import segment
from app.samples.evaluate import evaluate_all
from insurewise_common.errors import ValidationFailedError


def _findings(sentences: list[str], policy_type: str = "health") -> dict:
    found = RuleBasedExtractor().extract(segment([" ".join(sentences)]), policy_type)
    return {f.rule.id: f for f in found}


def test_accuracy_on_samples():
    scores = evaluate_all()
    tp = sum(s.true_positives for s in scores)
    fp = sum(len(s.false_positives) for s in scores)
    fn = sum(len(s.false_negatives) for s in scores)
    checked = sum(s.values_checked for s in scores)
    wrong = sum(len(s.value_errors) for s in scores)
    assert all(s.type_ok for s in scores)
    assert all(s.missing_ok for s in scores)
    assert tp / (tp + fp) >= 0.95, [s.false_positives for s in scores]
    assert tp / (tp + fn) >= 0.95, [s.false_negatives for s in scores]
    assert (checked - wrong) / checked >= 0.95, [s.value_errors for s in scores]


def test_favourable_wording_wins_over_trigger_without_value():
    found = _findings(["There is no co-payment applicable under this Policy."])
    assert found["copayment"].favourable is True
    assert found["copayment"].severity is Severity.GOOD
    assert found["copayment"].title == "No co-payment"


@pytest.mark.parametrize(("pct", "severity"), [(10, Severity.MEDIUM), (20, Severity.HIGH)])
def test_copayment_severity_escalates(pct, severity):
    found = _findings([f"A co-payment of {pct}% applies to every claim."])
    assert found["copayment"].severity is severity
    assert found["copayment"].explanation == f"You pay {pct}% of every claim yourself, every time."


def test_requires_value_prevents_generic_matches():
    # Mentions depreciation, but not a depreciation RATE: must not be reported.
    found = _findings(["We are not liable for depreciation, wear and tear."], "motor")
    assert "parts_depreciation" not in found


def test_rules_only_apply_to_their_policy_type():
    sentence = "A compulsory deductible of Rs. 1,000 applies to every claim."
    assert "compulsory_deductible" in _findings([sentence], "motor")
    assert "compulsory_deductible" not in _findings([sentence], "health")


def test_findings_are_sorted_by_severity_and_quote_evidence():
    found = RuleBasedExtractor().extract(
        segment(
            [
                "There is no co-payment applicable. Room rent is payable up to 1% of the Sum "
                "Insured per day."
            ]
        ),
        "health",
    )
    assert [f.severity for f in found] == [Severity.HIGH, Severity.GOOD]
    assert found[0].evidence[0].quote.startswith("Room rent")
    assert found[0].evidence[0].page == 1


def test_value_suffix_clarifies_percentages():
    found = _findings(["Room rent is payable up to 1% of the Sum Insured per day."])
    finding = found["room_rent_limit"]
    assert finding.value.display == "1%"  # the API's value field stays bare
    assert "up to 1% of the sum insured per day" in finding.explanation


@pytest.mark.parametrize(
    ("sentences", "rule_id", "confidence"),
    [
        # exact match of a rule that has no number to extract: still high confidence
        (
            ["All expenses are payable on a proportionate deduction basis."],
            "proportionate_deduction",
            "high",
        ),
        (["A co-payment of 20% applies to every claim."], "copayment", "high"),
        # mentioned without its number (rule does not require one): weaker evidence
        (["The moratorium period applies as per regulations."], "moratorium_period", "low"),
    ],
)
def test_confidence_is_relative_to_what_the_rule_can_score(sentences, rule_id, confidence):
    assert _findings(sentences)[rule_id].confidence == confidence


def test_long_quotes_are_trimmed():
    long_sentence = "A co-payment of 20% applies " + "and so on " * 60 + "."
    quote = _findings([long_sentence])["copayment"].evidence[0].quote
    assert len(quote) <= 320
    assert quote.endswith("…")


def test_detect_policy_type():
    health = segment(["Hospitalisation, sum insured, cashless network hospital, room rent. " * 2])
    motor = segment(["The vehicle, own damage, third party, IDV, garage, registration. " * 2])
    assert detect_policy_type(health)[0] == "health"
    assert detect_policy_type(motor)[0] == "motor"
    with pytest.raises(ValidationFailedError) as info:
        detect_policy_type(segment(["A recipe for mango pickle with mustard seeds."]))
    assert info.value.code == "UNSUPPORTED_DOCUMENT"


def test_missing_expected_lists_absent_key_clauses():
    found = RuleBasedExtractor().extract(segment(["A co-payment of 10% applies."]), "health")
    missing = {r.id for r in missing_expected(found, "health")}
    assert "claim_intimation_deadline" in missing
    assert "copayment" not in missing


def test_every_rule_is_explainable():
    for rule in RULES:
        assert rule.title and rule.explanation and rule.advice and rule.why_it_matters, rule.id
        if rule.value is not None:
            assert "{value}" in rule.explanation, rule.id
