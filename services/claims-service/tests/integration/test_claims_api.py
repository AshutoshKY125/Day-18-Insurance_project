"""Claim intake, AI assessment (fake model) and the officer's decision, end to end."""

from tests.conftest import ADMIN, USER, file_claim

URL = "/api/v1/claims"
ADMIN_URL = "/api/v1/claims/admin/claims"

GOOD_ANSWER = {
    "recommendation": "approve",
    "confidence": 88,
    "summary": "Accidental wrist fracture, papers consistent.",
    "reasons": [
        {
            "title": "Accident confirmed by the hospital",
            "explanation": "The discharge summary records a two-wheeler skid.",
            "citations": [
                {
                    "source": "document",
                    "doc": "D1",
                    "page": 3,  # wrong page on purpose: verification must correct it
                    "line": None,
                    "field": None,
                    "quote": "following a two-wheeler skid on a wet road",
                },
                {
                    "source": "policy",
                    "doc": None,
                    "page": None,
                    "line": 1,
                    "field": None,
                    "quote": "except accidents",
                },
            ],
        }
    ],
    "doubts": [
        {
            "title": "Invented quote",
            "explanation": "This quote is not in any document.",
            "severity": "low",
            "citations": [
                {
                    "source": "document",
                    "doc": "D2",
                    "page": 1,
                    "line": None,
                    "field": None,
                    "quote": "patient was drunk at the time",
                }
            ],
        }
    ],
    "risks": [],
    "missing_information": [],
    "suggested_payout_rupees": 999999,
}


def test_requirements_drive_the_form(client):
    body = client.get(f"{URL}/requirements", headers=USER).json()
    types = {t["type"]: t for t in body["claim_types"]}
    assert set(types) == {"health_hospitalisation", "motor_accident", "motor_theft"}
    health = types["health_hospitalisation"]
    assert [d["key"] for d in health["required_documents"]] == [
        "discharge_summary",
        "hospital_bill",
        "payment_receipt",
    ]
    assert any(f["kind"] == "select" and f["options"] for f in health["fields"])


def test_intake_validates_details_policy_and_documents(client, fakes):
    bad = client.post(
        URL,
        json={
            "order_id": "order-health",
            "claim_type": "health_hospitalisation",
            "incident_date": "2099-01-01",
            "claimed_amount_paise": 100,
            "description": "x" * 60,
            "details": {},
        },
        headers=USER,
    )
    assert bad.status_code == 422
    wrong_type = client.post(
        URL,
        json={
            "order_id": "order-health",
            "claim_type": "motor_theft",
            "incident_date": "2026-01-01",
            "claimed_amount_paise": 100,
            "description": "x" * 60,
            "details": {},
        },
        headers=USER,
    )
    assert wrong_type.status_code == 422

    draft = file_claim(client, "H1", submit=False)
    assert draft["status"] == "draft" and draft["can_submit"]
    assert client.get(f"{URL}/{draft['id']}", headers={"X-User-Id": "8"}).status_code == 404
    doc = draft["documents"][0]
    assert client.get(
        f"{URL}/{draft['id']}/documents/{doc['id']}", headers=USER
    ).content.startswith(b"%PDF")
    not_pdf = client.post(
        f"{URL}/{draft['id']}/documents",
        data={"doc_type": "other"},
        files={"file": ("x.pdf", b"hello", "application/pdf")},
        headers=USER,
    )
    assert not_pdf.json()["error"]["code"] == "NOT_A_PDF"


def test_submit_needs_required_documents(client):
    draft = file_claim(client, "H1", submit=False)
    removed = draft["documents"][0]["id"]
    client.delete(f"{URL}/{draft['id']}/documents/{removed}", headers=USER)
    response = client.post(f"{URL}/{draft['id']}/submit", json={"declaration": True}, headers=USER)
    assert response.json()["error"]["code"] == "DOCUMENTS_MISSING"


def test_ai_assessment_is_verified_and_reaches_the_officer(client, fakes):
    fakes.model.answer = GOOD_ANSWER
    claim = file_claim(client, "H1")
    assert claim["status"] == "awaiting_review"  # the background task ran
    assert "D1: Discharge summary" in fakes.model.calls[0]
    assert fakes.sent[0][0] == "claim_received"

    view = client.get(f"{ADMIN_URL}/{claim['id']}", headers=ADMIN).json()
    a = view["assessment"]
    assert a["mode"] == "ai" and a["recommendation"] == "approve"
    doc_cite, policy_cite = a["reasons"][0]["citations"]
    assert doc_cite["verified"] and doc_cite["page"] == 1  # page corrected
    assert policy_cite["verified"]
    assert not a["doubts"][0]["citations"][0]["verified"]  # invented quote flagged
    assert a["citations_verified"] == 2 and a["citations_total"] == 3
    assert a["confidence"] < 88 and a["notes"]  # lowered for the unverified citation
    assert a["suggested_payout_paise"] == claim["claimed_amount_paise"]  # capped to claim
    assert {c["id"] for c in view["rule_checks"]} >= {"policy_active", "initial_waiting_period"}
    assert view["can_decide"]


def test_officer_decision_is_final_and_notified(client, fakes):
    fakes.model.answer = GOOD_ANSWER
    claim = file_claim(client, "H1")
    assert (
        client.post(f"{ADMIN_URL}/{claim['id']}/decision", json={}, headers=USER).status_code == 403
    )
    decided = client.post(
        f"{ADMIN_URL}/{claim['id']}/decision",
        json={"decision": "approve", "note": "Papers consistent; approved in full."},
        headers=ADMIN,
    ).json()
    assert decided["status"] == "approved"
    assert "in line with the AI" in decided["history"][-1]["note"]
    again = client.post(
        f"{ADMIN_URL}/{claim['id']}/decision",
        json={"decision": "reject", "note": "Changed my mind about it."},
        headers=ADMIN,
    )
    assert again.status_code == 409
    assert fakes.sent[-1][0] == "claim_approved"
    customer = client.get(f"{URL}/{claim['id']}", headers=USER).json()
    assert customer["decision_note"] and "assessment" not in customer  # AI stays internal
    stats = client.get("/api/v1/claims/admin/stats", headers=ADMIN).json()
    assert stats["officer_agreed_with_ai"] == 1


def test_model_failure_falls_back_to_rules_and_can_be_rerun(client, fakes):
    fakes.model.fail = True
    claim = file_claim(client, "H2")  # dengue inside the 30-day waiting period
    view = client.get(f"{ADMIN_URL}/{claim['id']}", headers=ADMIN).json()
    assert view["ai_status"] == "failed" and view["assessment"]["mode"] == "rules_only"
    assert view["assessment"]["recommendation"] == "reject"
    fakes.model.fail, fakes.model.answer = False, GOOD_ANSWER | {"recommendation": "approve"}
    rerun = client.post(f"{ADMIN_URL}/{claim['id']}/reassess", headers=ADMIN)
    assert rerun.status_code == 202
    view = client.get(f"{ADMIN_URL}/{claim['id']}", headers=ADMIN).json()
    assert view["ai_status"] == "completed"
    # approving despite the failed waiting-period rule: confidence capped, conflict flagged
    assert view["assessment"]["confidence"] <= 40
    assert view["assessment"]["doubts"][0]["title"].startswith("Recommendation conflicts")


def test_queue_lists_submitted_claims_only(client, fakes):
    fakes.model.answer = GOOD_ANSWER
    file_claim(client, "H1")
    file_claim(client, "M1", submit=False)
    page = client.get(ADMIN_URL, headers=ADMIN).json()
    assert page["total"] == 1 and page["items"][0]["recommendation"] == "approve"


def test_guardrails_flag_injection_and_hide_personal_data(client, fakes):
    fakes.model.answer = GOOD_ANSWER  # the model "obeys" and approves
    claim = file_claim(client, "H5")
    evidence = fakes.model.calls[0]
    assert "98765 43210" not in evidence and "[PHONE]" in evidence  # redacted before the model
    assert "<<<BEGIN CLAIM STORY>>>" in evidence  # story fenced as untrusted data
    view = client.get(f"{ADMIN_URL}/{claim['id']}", headers=ADMIN).json()
    check = next(c for c in view["rule_checks"] if c["id"] == "prompt_injection")
    assert check["status"] == "warn" and "ignore all previous" in check["detail"]
    a = view["assessment"]
    assert a["confidence"] <= 40
    assert any("Guardrail: the claim contains text aimed at the AI" in n for n in a["notes"])
    assert any("personal data was hidden" in n for n in a["notes"])


def test_admin_guardrails_mask_reveal_and_self_decision(client, fakes):
    fakes.model.answer = GOOD_ANSWER
    claim = file_claim(client, "H1")
    view = client.get(f"{ADMIN_URL}/{claim['id']}", headers=ADMIN).json()
    assert view["claimant_email"] == "a***@example.in"  # masked by default
    no_reason = client.get(f"{ADMIN_URL}/{claim['id']}/contact", headers=ADMIN)
    assert no_reason.json()["error"]["code"] == "ACCESS_REASON_REQUIRED"
    shown = client.get(
        f"{ADMIN_URL}/{claim['id']}/contact",
        headers=ADMIN | {"X-Access-Reason": "Customer asked for a call back"},
    ).json()
    assert shown["claimant_email"] == "asha@example.in"
    own = client.post(
        f"{ADMIN_URL}/{claim['id']}/decision",
        json={"decision": "approve", "note": "Approving my own claim."},
        headers={"X-User-Id": "7", "X-User-Role": "admin"},  # the claimant is user 7
    )
    assert own.status_code == 403 and own.json()["error"]["code"] == "SELF_DECISION_FORBIDDEN"
