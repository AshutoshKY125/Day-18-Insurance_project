"""Back office: payment stats and the all-payments list are admin-only."""

import httpx

from tests.conftest import WEBHOOK
from tests.test_payments import INTENTS, USER, _confirm, _create

ADMIN = {"X-User-Id": "1", "X-User-Role": "admin"}


def test_admin_only(client):
    assert client.get("/api/v1/payments/admin/stats", headers=USER).status_code == 403
    assert client.get("/api/v1/payments/admin/payments").status_code == 401


def test_stats_and_list(client, orders):
    orders.post(WEBHOOK).mock(return_value=httpx.Response(200, json={}))
    paid = _create(client).json()
    _confirm(client, paid["id"])
    _create(client, key="idem-key-0002", order_ref="order-2", customer_name="Zoya Khan")
    client.post(
        f"{INTENTS}/{paid['id']}/refunds",
        json={"amount_paise": 1000, "reason": "test"},
        headers={"Idempotency-Key": "refund-key-1"},
    )

    stats = client.get("/api/v1/payments/admin/stats", headers=ADMIN).json()
    assert stats["payments_total"] == 2
    assert stats["by_status"] == {"partially_refunded": 1, "requires_payment": 1}
    assert stats["captured_paise"] == paid["amount_paise"]
    assert (stats["refunded_paise"], stats["refunds_count"]) == (1000, 1)

    page = client.get("/api/v1/payments/admin/payments", headers=ADMIN).json()
    assert page["total"] == 2 and page["items"][0]["customer_id"] == 7
    found = client.get("/api/v1/payments/admin/payments?q=zoya", headers=ADMIN).json()
    assert [p["order_ref"] for p in found["items"]] == ["order-2"]
    waiting = client.get("/api/v1/payments/admin/payments?status=requires_payment", headers=ADMIN)
    assert waiting.json()["total"] == 1
