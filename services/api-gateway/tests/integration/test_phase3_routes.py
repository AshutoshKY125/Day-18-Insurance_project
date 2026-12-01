"""Routes added in Phase 3: catalogue (public) and vehicles (public, stricter rate limit)."""

import httpx
import pytest

from app.routing import AuthMode, match_route

CATALOGUE = "http://catalogue.test"
VEHICLES = "http://vehicles.test"


@pytest.mark.parametrize(
    ("path", "upstream", "bucket"),
    [
        ("/api/v1/catalogue/products", "catalogue", "default"),
        ("/api/v1/catalogue/products/x/quote", "catalogue", "default"),
        ("/api/v1/vehicles/MH12AB1234/insurance-status", "vehicles", "lookup"),
    ],
)
def test_new_routes_are_public(path, upstream, bucket):
    rule = match_route(path)
    assert (rule.upstream, rule.auth, rule.rate_limit) == (upstream, AuthMode.PUBLIC, bucket)


def test_catalogue_forwarded_with_query_and_cache_header(client, upstreams):
    route = upstreams.get(f"{CATALOGUE}/api/v1/catalogue/products").mock(
        return_value=httpx.Response(
            200, json={"items": []}, headers={"Cache-Control": "public, max-age=300"}
        )
    )
    response = client.get("/api/v1/catalogue/products?category=health&page=2")
    assert response.status_code == 200
    assert route.calls.last.request.url.query == b"category=health&page=2"
    # The gateway keeps the catalogue's caching decision instead of forcing no-store.
    assert response.headers["Cache-Control"] == "public, max-age=300"


def test_quote_post_body_is_forwarded(client, upstreams):
    route = upstreams.post(f"{CATALOGUE}/api/v1/catalogue/products/p/quote").mock(
        return_value=httpx.Response(200, json={"total_premium_paise": 1})
    )
    client.post("/api/v1/catalogue/products/p/quote", json={"category": "health"})
    assert route.calls.last.request.content == b'{"category":"health"}'


def test_vehicle_lookup_rate_limited_separately(make_client, upstreams):
    client = make_client(rate_limit_lookup_per_minute=2)
    upstreams.get(url__regex=rf"{VEHICLES}/api/v1/vehicles/.*").mock(
        return_value=httpx.Response(200, json={"status": "active"})
    )
    upstreams.get(f"{CATALOGUE}/api/v1/catalogue/categories").mock(
        return_value=httpx.Response(200, json=[])
    )
    path = "/api/v1/vehicles/MH12AB1234/insurance-status"
    assert [client.get(path).status_code for _ in range(3)] == [200, 200, 429]
    # The catalogue uses the default bucket, so it is unaffected.
    assert client.get("/api/v1/catalogue/categories").status_code == 200


def test_vehicle_service_down_is_503_naming_the_service(client, upstreams):
    upstreams.get(url__regex=rf"{VEHICLES}/.*").mock(side_effect=httpx.ConnectError("down"))
    response = client.get("/api/v1/vehicles/MH12AB1234/insurance-status")
    assert response.status_code == 503
    assert response.json()["error"]["details"] == {"service": "vehicles"}
