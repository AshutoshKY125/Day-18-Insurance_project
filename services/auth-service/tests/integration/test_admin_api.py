"""Back office: user statistics are admin-only."""

ADMIN = {"X-User-Id": "1", "X-User-Role": "admin"}


def test_customers_get_403(client, registered):
    customer = {"X-User-Id": str(registered["user"]["id"])}
    assert client.get("/api/v1/auth/admin/stats", headers=customer).status_code == 403


def test_stats_count_users_and_list_newest(client, registered):
    stats = client.get("/api/v1/auth/admin/stats", headers=ADMIN).json()
    assert (stats["users_total"], stats["customers"], stats["admins"]) == (1, 1, 0)
    assert stats["new_last_7_days"] == 1 and stats["active"] == 1
    assert stats["recent"][0]["email"] == "a***@example.in"  # masked in admin views
