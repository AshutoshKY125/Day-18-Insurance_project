"""Back office: admins see and act on every order; customers get 403."""

from tests.conftest import TOTAL, USER, create, health_order, send_event

ADMIN = {"X-User-Id": "1", "X-User-Role": "admin"}


def test_customers_cannot_use_admin_routes(client):
    assert client.get("/api/v1/orders/admin/stats", headers=USER).status_code == 403
    assert client.get("/api/v1/orders/admin/orders").status_code == 401


def test_stats_count_orders_revenue_and_refunds(client):
    paid = create(client).json()
    send_event(client, paid)
    create(client, key="order-key-0002")  # stays pending
    client.post(f"/api/v1/orders/{paid['id']}/cancel", headers=USER)  # free-look refund

    stats = client.get("/api/v1/orders/admin/stats", headers=ADMIN).json()
    assert stats["orders_total"] == 2
    assert stats["by_status"] == {"refunded": 1, "pending_payment": 1}
    assert stats["policies_issued"] == 1
    assert stats["revenue_paise"] == TOTAL
    assert stats["net_revenue_paise"] == 0
    assert len(stats["last_7_days"]) == 7
    assert stats["last_7_days"][-1]["orders"] == 2


def test_list_filters_and_searches_all_customers(client):
    mine = create(client).json()
    create(client, body=health_order(), key="order-key-0003", headers={"X-User-Id": "8"})

    page = client.get("/api/v1/orders/admin/orders", headers=ADMIN).json()
    assert page["total"] == 2
    assert {row["user_id"] for row in page["items"]} == {7, 8}

    ref = mine["order_ref"].lower()  # search is case-insensitive
    found = client.get(f"/api/v1/orders/admin/orders?q={ref}", headers=ADMIN).json()
    assert found["total"] == 1 and found["items"][0]["id"] == mine["id"]
    pending = client.get("/api/v1/orders/admin/orders?status=issued", headers=ADMIN).json()
    assert pending["total"] == 0
    detail = client.get(f"/api/v1/orders/admin/orders/{mine['id']}", headers=ADMIN).json()
    assert detail["user_id"] == 7


def test_admin_free_look_refund_uses_customer_rules(client, fakes):
    order = create(client).json()
    send_event(client, order)
    done = client.post(f"/api/v1/orders/admin/orders/{order['id']}/cancel", headers=ADMIN).json()
    assert done["status"] == "refunded" and done["refunded_paise"] == TOTAL
    assert "by an administrator" in done["history"][-1]["note"]
    assert fakes.payments.refunds[0]["key"] == f"free-look-{order['id']}"


def test_unknown_order_is_404(client):
    assert client.get("/api/v1/orders/admin/orders/nope", headers=ADMIN).status_code == 404
