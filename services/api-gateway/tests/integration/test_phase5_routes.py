"""Phase 5 routes: the coverage advisor (optional auth, default bucket)."""

import httpx

from app.routing import AuthMode, match_route
from tests.conftest import make_token

ADVISOR = "http://advisor.test"
PLANS = "/api/v1/advisor/plans"


def test_route_table():
    assert match_route(PLANS).auth is AuthMode.OPTIONAL
    assert match_route(PLANS).bucket_for("POST") == "default"
    assert match_route("/api/v1/advisor/assumptions").auth is AuthMode.PUBLIC


def test_guest_and_logged_in_plans_are_forwarded(client, upstreams):
    route = upstreams.post(f"{ADVISOR}{PLANS}").mock(return_value=httpx.Response(200, json={}))
    client.post(PLANS, json={"age": 30})
    assert "x-user-id" not in route.calls.last.request.headers

    client.post(PLANS, json={"age": 30}, headers={"Authorization": f"Bearer {make_token('4')}"})
    assert route.calls.last.request.headers["X-User-Id"] == "4"
    assert route.calls.last.request.content == b'{"age":30}'
