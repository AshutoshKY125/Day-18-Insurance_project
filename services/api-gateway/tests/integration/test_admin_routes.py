"""Admin back office: the gateway lets only admin tokens through to /admin paths."""

import httpx
import pytest

from tests.conftest import make_token

ADMIN_PATHS = [
    "/api/v1/orders/admin/stats",
    "/api/v1/payments/admin/payments",
    "/api/v1/auth/admin/stats",
]


@pytest.mark.parametrize("path", ADMIN_PATHS)
def test_admin_paths_need_a_token(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ADMIN_PATHS)
def test_customers_get_403(client, path):
    response = client.get(path, headers={"Authorization": f"Bearer {make_token('7')}"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ADMIN_ONLY"


def test_admin_token_is_forwarded_with_role(client, upstreams):
    route = upstreams.get("http://orders.test/api/v1/orders/admin/stats").mock(
        return_value=httpx.Response(200, json={})
    )
    token = make_token("2", role="admin")
    assert (
        client.get(
            "/api/v1/orders/admin/stats", headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 200
    )
    sent = route.calls.last.request.headers
    assert (sent["X-User-Id"], sent["X-User-Role"]) == ("2", "admin")


def test_claims_routes_need_login_and_admin_role(client):
    assert client.get("/api/v1/claims").status_code == 401
    assert client.get("/api/v1/claims/admin/claims").status_code == 401
