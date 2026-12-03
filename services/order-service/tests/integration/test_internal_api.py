"""Internal policy snapshot used by claims-service."""

from tests.conftest import USER, create, send_event


def test_policy_snapshot_has_claim_facts(client):
    order = create(client).json()
    send_event(client, order)
    snap = client.get(f"/api/v1/internal/policies/{order['id']}").json()
    assert snap["user_id"] == int(USER["X-User-Id"])
    assert snap["status"] == "issued" and snap["policy_number"]
    assert snap["cover_start"] and snap["cover_end"]
    assert snap["sum_insured_paise"] > 0
    assert snap["proposer_name"]


def test_unknown_order_is_404(client):
    assert client.get("/api/v1/internal/policies/nope").status_code == 404
