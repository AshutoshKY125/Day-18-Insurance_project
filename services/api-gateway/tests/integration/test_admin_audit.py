"""Admin access log: every admin request is recorded with who, what, when and why."""

import httpx

from tests.conftest import make_token

ADMIN = {"Authorization": f"Bearer {make_token('2', role='admin')}"}
CUSTOMER = {"Authorization": f"Bearer {make_token('7')}"}


def test_admin_requests_are_logged_with_reason(make_client, upstreams, tmp_path):
    client = make_client(admin_audit_path=tmp_path / "admin.jsonl")
    upstreams.get("http://orders.test/api/v1/orders/admin/orders/o1").mock(
        return_value=httpx.Response(200, json={})
    )
    headers = ADMIN | {"X-Access-Reason": "Customer called about refund\n#2"}
    assert client.get("/api/v1/orders/admin/orders/o1", headers=headers).status_code == 200
    upstreams.get("http://orders.test/api/v1/orders/admin/stats").mock(
        return_value=httpx.Response(500, json={})
    )
    assert client.get("/api/v1/orders/admin/stats", headers=ADMIN).status_code == 500

    log = client.get("/api/v1/admin/access-log", headers=ADMIN).json()["items"]
    assert [e["path"] for e in log] == [
        "/api/v1/admin/access-log",  # reading the log is logged too
        "/api/v1/orders/admin/stats",  # failures are logged as well
        "/api/v1/orders/admin/orders/o1",
    ]
    detail = log[2]
    assert detail["admin_id"] == 2 and detail["status"] == 200 and detail["method"] == "GET"
    assert detail["reason"] == "Customer called about refund #2"  # no newline: no log injection
    assert log[1]["status"] == 500


def test_customers_and_guests_cannot_read_the_log(make_client, tmp_path):
    client = make_client(admin_audit_path=tmp_path / "admin.jsonl")
    assert client.get("/api/v1/admin/access-log", headers=CUSTOMER).status_code == 403
    assert client.get("/api/v1/admin/access-log").status_code == 401


def test_customer_requests_are_not_logged(make_client, upstreams, tmp_path):
    client = make_client(admin_audit_path=tmp_path / "admin.jsonl")
    upstreams.get("http://orders.test/api/v1/orders").mock(
        return_value=httpx.Response(200, json={})
    )
    client.get("/api/v1/orders", headers=CUSTOMER)
    assert not (tmp_path / "admin.jsonl").exists()
