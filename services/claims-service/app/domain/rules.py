"""Deterministic claim checks: the facts no model should be trusted to compute.

Dates, amounts, policy status and paperwork are checked here in plain Python, the same way
every time. Their results are shown to the human validator AND given to the model as
established facts, so the model reasons about the story and the documents, not arithmetic.

Each check returns ``pass``, ``warn`` (worth a human look) or ``fail`` (a policy rule is
broken). A ``fail`` does not reject the claim by itself: the validator decides.
"""

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Literal

from app.domain.catalog import ClaimType, spec_for

Status = Literal["pass", "warn", "fail"]

#: IRDAI standard: illness claims in the first 30 days are excluded; accidents are not.
INITIAL_WAITING_DAYS = 30
#: Typical deadlines in Indian policy wordings.
HEALTH_SUBMISSION_DAYS = 30  # documents within 30 days of discharge
MOTOR_INTIMATION_DAYS = 7  # intimate an accident within 7 days
THEFT_FIR_DAYS = 1  # FIR within 24 hours of discovering a theft
MIN_HOSPITAL_HOURS_DAYS = 1  # at least one night unless it is a day-care procedure
ISSUED = "issued"
THIRD_PARTY_ONLY = "third_party"


@dataclass(frozen=True)
class RuleCheck:
    id: str
    label: str
    status: Status
    detail: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _reg(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _d(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _rupees(paise: int) -> str:
    return f"Rs. {paise / 100:,.2f}"


def run_checks(
    *,
    claim_type: str,
    incident_date: date,
    claimed_amount_paise: int,
    details: dict[str, Any],
    policy: dict[str, Any],
    document_types: list[str],
    duplicate_documents: list[str],
    submitted_on: date,
) -> list[RuleCheck]:
    """All checks for one claim, in the order the validator reads them."""
    spec = spec_for(claim_type)
    checks: list[RuleCheck] = []
    add = checks.append

    status = policy.get("status")
    add(
        RuleCheck(
            "policy_active",
            "Policy is active",
            "pass" if status == ISSUED else "fail",
            f"Policy {policy.get('policy_number') or '-'} status: {status}.",
        )
    )

    start, end = _d(policy.get("cover_start")), _d(policy.get("cover_end"))
    in_cover = bool(start and end and start <= incident_date <= end)
    add(
        RuleCheck(
            "incident_in_cover",
            "Incident date is inside the cover period",
            "pass" if in_cover else "fail",
            f"Incident {incident_date:%d %b %Y}; cover {start or '-'} to {end or '-'}.",
        )
    )

    matches = policy.get("category") in spec.categories
    add(
        RuleCheck(
            "claim_type_matches_policy",
            "Claim type is covered by this kind of policy",
            "pass" if matches else "fail",
            f"{spec.label} on a {policy.get('category')} policy ({policy.get('plan_type')}).",
        )
    )

    sum_insured = policy.get("sum_insured_paise")
    if sum_insured:
        add(
            RuleCheck(
                "amount_within_cover",
                "Claimed amount is within the sum insured / IDV",
                "pass" if claimed_amount_paise <= sum_insured else "fail",
                f"Claimed {_rupees(claimed_amount_paise)}; limit {_rupees(sum_insured)}.",
            )
        )

    missing = [d for d in spec.required_documents if d not in document_types]
    add(
        RuleCheck(
            "required_documents",
            "All required documents are attached",
            "fail" if missing else "pass",
            f"Missing: {', '.join(missing)}."
            if missing
            else "Every required document is attached.",
        )
    )
    if duplicate_documents:
        add(
            RuleCheck(
                "duplicate_documents",
                "Documents are not reused from another claim",
                "warn",
                f"Already used in another claim: {', '.join(duplicate_documents)}.",
            )
        )

    if claim_type == ClaimType.HEALTH_HOSPITALISATION:
        checks += _health_checks(incident_date, details, policy, submitted_on, start)
    else:
        checks += _motor_checks(claim_type, incident_date, details, policy, submitted_on)
    return checks


def _health_checks(
    incident: date, details: dict[str, Any], policy: dict[str, Any], today: date, start: date | None
) -> list[RuleCheck]:
    out: list[RuleCheck] = []
    cause = details.get("cause")
    if start:
        days_in = (incident - start).days
        in_waiting = days_in < INITIAL_WAITING_DAYS
        status: Status = "fail" if in_waiting and cause != "accident" else "pass"
        detail = (
            f"Incident {days_in} day(s) after cover started; illness claims are excluded "
            f"in the first {INITIAL_WAITING_DAYS} days (accidents are not)."
        )
        out.append(
            RuleCheck(
                "initial_waiting_period", "Outside the initial waiting period", status, detail
            )
        )

    if details.get("pre_existing_condition") in ("yes", "not_sure"):
        out.append(
            RuleCheck(
                "pre_existing",
                "No pre-existing condition declared",
                "warn",
                "The claimant says the condition may have existed before the policy.",
            )
        )

    admitted, discharged = _d(details.get("admission_date")), _d(details.get("discharge_date"))
    if admitted and discharged:
        nights = (discharged - admitted).days
        day_care = details.get("treatment_type") == "day_care"
        out.append(
            RuleCheck(
                "hospital_stay",
                "Hospital stay meets the 24-hour rule",
                "pass" if day_care or nights >= MIN_HOSPITAL_HOURS_DAYS else "warn",
                f"{nights} night(s); {'day-care procedure' if day_care else 'in-patient'}.",
            )
        )
        late = (today - discharged).days
        out.append(
            RuleCheck(
                "submitted_in_time",
                f"Submitted within {HEALTH_SUBMISSION_DAYS} days of discharge",
                "pass" if late <= HEALTH_SUBMISSION_DAYS else "warn",
                f"Submitted {late} day(s) after discharge.",
            )
        )
        if admitted != incident:
            out.append(
                RuleCheck(
                    "dates_consistent",
                    "Incident date matches the admission date",
                    "warn",
                    f"Incident {incident}, admission {admitted}.",
                )
            )

    if policy.get("plan_type") == "individual" and details.get("patient_relationship") != "self":
        out.append(
            RuleCheck(
                "patient_covered",
                "Patient is covered by the policy",
                "fail",
                "An individual policy covers only the policyholder.",
            )
        )
    if details.get("other_insurance") == "yes":
        out.append(
            RuleCheck(
                "other_insurance",
                "No claim with another insurer",
                "warn",
                "Part of the claim is with another insurer: check for double recovery.",
            )
        )
    return out


def _motor_checks(
    claim_type: str, incident: date, details: dict[str, Any], policy: dict[str, Any], today: date
) -> list[RuleCheck]:
    out: list[RuleCheck] = []
    own_cover = policy.get("plan_type") != THIRD_PARTY_ONLY
    out.append(
        RuleCheck(
            "own_damage_cover",
            "Policy covers damage to / theft of your own vehicle",
            "pass" if own_cover else "fail",
            f"Plan: {policy.get('plan_type')} (third-party-only plans do not).",
        )
    )
    on_policy = _reg(policy.get("vehicle_registration_number"))
    claimed = _reg(details.get("vehicle_registration"))
    out.append(
        RuleCheck(
            "vehicle_matches",
            "Vehicle is the one on the policy",
            "pass" if on_policy and on_policy == claimed else "fail",
            f"Claim: {claimed or '-'}; policy: {on_policy or '-'}.",
        )
    )
    if claim_type == ClaimType.MOTOR_ACCIDENT:
        if details.get("driver_licence_valid") != "yes":
            out.append(
                RuleCheck(
                    "valid_licence",
                    "Driver held a valid licence",
                    "fail",
                    "Own-damage claims need a validly licensed driver.",
                )
            )
        late = (today - incident).days
        out.append(
            RuleCheck(
                "intimated_in_time",
                f"Reported within {MOTOR_INTIMATION_DAYS} days",
                "pass" if late <= MOTOR_INTIMATION_DAYS else "warn",
                f"Reported {late} day(s) after the accident.",
            )
        )
        if details.get("third_party_involved") == "yes" and details.get("police_informed") != "yes":
            out.append(
                RuleCheck(
                    "police_for_third_party",
                    "Police informed when a third party is involved",
                    "warn",
                    "A third party was involved but the police were not informed.",
                )
            )
    else:
        fir = _d(details.get("fir_date"))
        if fir:
            delay = (fir - incident).days
            out.append(
                RuleCheck(
                    "fir_in_time",
                    "FIR filed within 24 hours",
                    "pass" if 0 <= delay <= THEFT_FIR_DAYS else "warn",
                    f"FIR filed {delay} day(s) after the theft.",
                )
            )
        if details.get("keys_available") != "all":
            out.append(
                RuleCheck(
                    "keys_available",
                    "All original keys handed over",
                    "warn",
                    "Missing keys are a common sign of negligence or a staged theft.",
                )
            )
    return out


def summarise(checks: list[RuleCheck]) -> dict[str, int]:
    out = {"pass": 0, "warn": 0, "fail": 0}
    for c in checks:
        out[c.status] += 1
    return out
