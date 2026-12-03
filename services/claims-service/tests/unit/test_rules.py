"""The deterministic checks behind every claim, on the sample scenarios."""

from app.domain.rules import run_checks
from insurewise_common.clock import today_ist
from tests.conftest import make_policy, sample


def _checks(key: str, policy: dict, **overrides) -> dict[str, str]:
    s = sample(key, policy["category"])
    out = run_checks(
        claim_type=s.claim_type,
        incident_date=overrides.get("incident", s.incident_date),
        claimed_amount_paise=round(s.claimed_rupees * 100),
        details=s.details,
        policy=policy,
        document_types=[d[0] for d in s.documents],
        duplicate_documents=[],
        submitted_on=today_ist(),
    )
    return {c.id: c.status for c in out}


def test_genuine_health_accident_passes_every_hard_check():
    checks = _checks("H1", make_policy("health"))
    assert "fail" not in checks.values()
    assert checks["initial_waiting_period"] == "pass"  # accidents are not waited


def test_illness_in_first_30_days_fails_the_waiting_period():
    assert _checks("H2", make_policy("health"))["initial_waiting_period"] == "fail"


def test_cancelled_policy_and_incident_outside_cover_fail():
    checks = _checks("H1", make_policy("health", status="refunded"))
    assert checks["policy_active"] == "fail"
    policy = make_policy("health", cover_start="2027-01-01", cover_end="2027-12-31")
    assert _checks("H1", policy)["incident_in_cover"] == "fail"


def test_motor_checks_vehicle_and_plan():
    policy = make_policy("motor_car")
    assert _checks("M1", policy)["vehicle_matches"] == "pass"
    other = make_policy("motor_car", vehicle_registration_number="MH12AB0001")
    assert _checks("M1", other)["vehicle_matches"] == "fail"
    tp = make_policy("motor_car", plan_type="third_party")
    assert _checks("M1", tp)["own_damage_cover"] == "fail"


def test_theft_with_missing_keys_is_flagged():
    assert _checks("M3", make_policy("motor_car"))["keys_available"] == "warn"
