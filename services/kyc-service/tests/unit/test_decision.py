"""Cross-validation and the decision rules, without any HTTP."""

from datetime import date

from app.domain.catalog import IdType, KycStatus, id_number_valid, mask, normalise_id_number
from app.domain.decision import decide, name_similarity, run_checks
from tests.conftest import clean_ai

DECLARED = {
    "full_name": "Asha Verma",
    "date_of_birth": "1992-04-02",
    "gender": "female",
    "id_type": "aadhaar",
}
TODAY = date(2026, 12, 3)


def _decide(ai, declared=DECLARED, duplicates=0, quality=None):
    checks = run_checks(
        declared=declared,
        id_last4="5204",
        challenge_code="two_fingers",
        ai=ai,
        quality=quality or {},
        duplicate_accounts=duplicates,
        today=TODAY,
    )
    return decide(checks), {c.id: c.status for c in checks}


def test_everything_consistent_is_verified():
    (status, risk, reasons), _ = _decide(clean_ai())
    assert status is KycStatus.VERIFIED and risk == 0 and reasons == []


def test_names_tolerate_order_and_initials_but_not_other_people():
    assert name_similarity("Asha Verma", "VERMA ASHA") == 1.0
    assert name_similarity("Asha Verma", "Asha K. Verma") > 0.85
    assert name_similarity("Asha Verma", "Rohan Gupta") < 0.6


def test_objective_failures_reject():
    (status, _, reasons), checks = _decide(clean_ai(document__id_number="XXXX XXXX 9999"))
    assert status is KycStatus.REJECTED and checks["id_number_match"] == "fail"
    assert "ID number" in reasons[0]
    passport = DECLARED | {"id_type": "passport"}
    ai = clean_ai(document__detected_type="passport", document__expiry_date="2025-01-01")
    (status, _, _), checks = _decide(ai, passport)
    assert status is KycStatus.REJECTED and checks["not_expired"] == "fail"
    (status, _, _), _ = _decide(clean_ai(document__glare="severe"))
    assert status is KycStatus.REJECTED


def test_judgement_calls_need_a_person():
    for ai in (
        clean_ai(face__comparison="uncertain"),
        clean_ai(liveness__gesture_seen="open_palm"),
        clean_ai(document__tampering_suspected=True, document__tampering_signs=["font"]),
        clean_ai(liveness__single_real_person="no"),
    ):
        (status, risk, _), _ = _decide(ai)
        assert status is KycStatus.MANUAL_REVIEW and risk > 0
    (status, _, _), checks = _decide(clean_ai(), duplicates=2)
    assert status is KycStatus.MANUAL_REVIEW and checks["duplicate_id"] == "warn"


def test_minors_are_rejected():
    (status, _, _), checks = _decide(clean_ai(), DECLARED | {"date_of_birth": "2012-01-01"})
    assert checks["adult"] == "fail" and status is KycStatus.REJECTED


def test_id_numbers_are_validated_and_masked():
    number = normalise_id_number("4728 1936 5204")
    assert id_number_valid(IdType.AADHAAR, number) and mask(number) == "XXXXXXXX5204"
    assert id_number_valid(IdType.PAN, normalise_id_number("bqjpv4821k"))
    assert not id_number_valid(IdType.PASSPORT, "12345")


def test_dates_printed_day_first_are_understood():
    (status, _, _), checks = _decide(clean_ai(document__date_of_birth="02/04/1992"))
    assert checks["dob_match"] == "pass" and status is KycStatus.VERIFIED
