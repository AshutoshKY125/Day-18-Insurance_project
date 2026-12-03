import email
from email import policy

import pytest

from app.domain.templates import SUBJECTS, render
from insurewise_common.errors import ValidationFailedError
from tests.conftest import payload

SEND = "/api/v1/internal/notifications"


# ---------------------------------------------------------------------------- templates
def test_policy_issued_renders_text_and_html():
    subject, text, html = render("policy_issued", payload()["data"] | {"name": "Asha"})
    assert subject == "Your policy IW/HLT/2026/000001 is active"
    assert "₹23,276.02" in text  # the inr filter formats paise
    assert "free-look" in text
    assert "<strong>IW/HLT/2026/000001</strong>" in html


def test_html_is_escaped_but_text_is_not():
    data = payload()["data"] | {"name": "<script>alert(1)</script>"}
    _, text, html = render("policy_issued", data)
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "<script>" in text  # plain text must not show &lt; entities


def test_missing_data_is_an_error_not_a_blank():
    with pytest.raises(ValidationFailedError) as info:
        render("policy_issued", {"name": "Asha"})
    assert info.value.code == "TEMPLATE_DATA_MISSING"


@pytest.mark.parametrize("template", sorted(SUBJECTS))
def test_every_template_has_both_formats(template):
    data = {
        "name": "A",
        "policy_number": "P",
        "product_name": "X",
        "insurer_name": "Y",
        "start_date": "d1",
        "end_date": "d2",
        "amount_paise": 100,
        "free_look_days": 0,
        "payment_id": "pay_1",
        "order_ref": "ORD-1",
        "method": "UPI",
        "reason": "Declined",
        # claims-service templates
        "claim_ref": "CLM-2026-000001",
        "claim_type": "Hospitalisation (reimbursement)",
        "amount": "Rs. 1,000.00",
        "claimed": "Rs. 1,000.00",
        "approved": "Rs. 900.00",
        "note": "Approved after review.",
    }
    subject, text, html = render(template, data)
    assert subject and text and "<html" in html


# ------------------------------------------------------------------------------- deliver
def test_send_creates_message_and_eml_file(client, outbox):
    response = client.post(SEND, json=payload())
    assert response.status_code == 202
    body = response.get_json()
    assert body["duplicate"] is False

    files = list(outbox.glob("*.eml"))
    assert len(files) == 1
    message = email.message_from_bytes(files[0].read_bytes(), policy=policy.default)
    assert message["To"] == "Asha Rao <asha@example.in>"
    assert message["Subject"] == "Your policy IW/HLT/2026/000001 is active"
    assert message.get_body(("plain",)).get_content().startswith("Hi Asha Rao,")
    assert message.get_body(("html",)) is not None


def test_same_event_twice_is_sent_once(client, outbox):
    first = client.post(SEND, json=payload())
    second = client.post(SEND, json=payload())
    assert (first.status_code, second.status_code) == (202, 200)
    assert second.get_json()["duplicate"] is True
    assert second.get_json()["id"] == first.get_json()["id"]
    assert len(list(outbox.glob("*.eml"))) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"template": "spam"},
        {"to": {"email": "not-an-email"}},
        {"dedupe_key": ""},
        {"unexpected": 1},
        {"data": {"name": "only"}},  # template data missing -> 422 from rendering
    ],
)
def test_invalid_requests_are_422(client, bad):
    response = client.post(SEND, json=payload(**bad))
    assert response.status_code == 422


def test_internal_endpoint_needs_the_key(client):
    client.environ_base.pop("HTTP_X_INTERNAL_KEY")
    assert client.post(SEND, json=payload()).status_code == 401


# --------------------------------------------------------------------------------- inbox
def test_inbox_shows_only_my_messages(client):
    client.post(SEND, json=payload())
    client.post(SEND, json=payload(dedupe_key="other", user_id=8))

    mine = client.get("/api/v1/notifications", headers={"X-User-Id": "7"}).get_json()["items"]
    assert [m["subject"] for m in mine] == ["Your policy IW/HLT/2026/000001 is active"]
    assert mine[0]["preview"].startswith("Hi Asha Rao,")

    full = client.get(f"/api/v1/notifications/{mine[0]['id']}", headers={"X-User-Id": "7"})
    assert "Policy number" in full.get_json()["body_text"]
    other = client.get(f"/api/v1/notifications/{mine[0]['id']}", headers={"X-User-Id": "8"})
    assert other.status_code == 404


def test_inbox_requires_login(client):
    assert client.get("/api/v1/notifications").status_code == 401


def test_health(client):
    assert client.get("/ready").get_json()["checks"] == {"database": "ok"}
