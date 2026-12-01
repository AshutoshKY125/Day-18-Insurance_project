import pytest

from app.models import Product

BASE = "/api/v1/catalogue"
LAKH = 100_000 * 100


def _first_slug(client, **params) -> str:
    return client.get(f"{BASE}/products", params=params | {"page_size": 1}).json()["items"][0][
        "slug"
    ]


# ------------------------------------------------------------------------------- browse
def test_list_defaults_to_cheapest_first(client, seeded):
    body = client.get(f"{BASE}/products").json()
    assert body["total"] == 60
    assert body["pages"] == 3
    premiums = [p["indicative_premium_paise"] for p in body["items"]]
    assert premiums == sorted(premiums)
    card = body["items"][0]
    assert card["indicative_premium_display"].endswith("/year")
    assert card["highlights"]


def test_filters_combine(client, seeded):
    body = client.get(
        f"{BASE}/products", params={"category": "health", "plan_type": "family_floater"}
    ).json()
    assert body["total"] == 8
    assert {p["plan_type"] for p in body["items"]} == {"family_floater"}

    by_insurer = client.get(f"{BASE}/products", params={"insurer": "abhay-life"}).json()
    assert by_insurer["total"] == 4
    assert {p["insurer"]["slug"] for p in by_insurer["items"]} == {"abhay-life"}


def test_premium_and_rating_filters(client, seeded):
    cheap = client.get(f"{BASE}/products", params={"max_premium_paise": 300_000}).json()
    assert all(p["indicative_premium_paise"] <= 300_000 for p in cheap["items"])
    good = client.get(f"{BASE}/products", params={"min_rating": 4.5}).json()
    assert all(p["rating"] >= 4.5 for p in good["items"])


def test_sort_by_claim_ratio(client, seeded):
    items = client.get(f"{BASE}/products", params={"sort": "claim_ratio", "page_size": 100}).json()[
        "items"
    ]
    ratios = [p["insurer"]["claim_settlement_ratio_bps"] for p in items]
    assert ratios == sorted(ratios, reverse=True)


def test_pagination_never_repeats_or_skips(client, seeded):
    seen = []
    for page in (1, 2, 3, 4):
        seen += [
            p["slug"]
            for p in client.get(
                f"{BASE}/products", params={"sort": "rating", "page": page, "page_size": 17}
            ).json()["items"]
        ]
    assert len(seen) == len(set(seen)) == 60


def test_search_matches_product_or_insurer_name(client, seeded):
    by_insurer = client.get(f"{BASE}/products", params={"q": "abhay"}).json()
    assert by_insurer["total"] == 4
    by_product = client.get(f"{BASE}/products", params={"q": "senior care"}).json()
    assert by_product["total"] == 3


def test_search_wildcards_are_literal(client, seeded):
    # Unescaped, "%" or "_" would match everything.
    assert client.get(f"{BASE}/products", params={"q": "%%"}).json()["total"] == 0
    assert client.get(f"{BASE}/products", params={"q": "__"}).json()["total"] == 0


def test_inactive_products_are_hidden(client, seeded, db):
    product = db.query(Product).filter_by(slug="suraksha-arogya-secure").one()
    product.is_active = False
    db.commit()
    assert client.get(f"{BASE}/products").json()["total"] == 59
    assert client.get(f"{BASE}/products/suraksha-arogya-secure").status_code == 404


def test_invalid_query_parameters_are_422(client, seeded):
    assert client.get(f"{BASE}/products", params={"category": "pets"}).status_code == 422
    assert client.get(f"{BASE}/products", params={"page_size": 500}).status_code == 422
    assert client.get(f"{BASE}/products", params={"sort": "random"}).status_code == 422


def test_reads_are_cacheable(client, seeded):
    for path in ("/products", "/categories", "/insurers", "/products/suraksha-arogya-secure"):
        assert client.get(f"{BASE}{path}").headers["Cache-Control"] == "public, max-age=300"


# ------------------------------------------------------------------------------- detail
def test_product_detail(client, seeded):
    body = client.get(f"{BASE}/products/prithvi-family-shield").json()
    assert body["insurer"]["name"] == "Prithvi General Insurance"
    assert body["quote_hints"]["max_adults"] == 2
    labels = [f["label"] for f in body["feature_list"]]
    assert "Co-payment" in labels
    assert all(f["help"] for f in body["feature_list"])


def test_unknown_product_404(client, seeded):
    response = client.get(f"{BASE}/products/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_insurers_and_categories(client, seeded):
    insurers = client.get(f"{BASE}/insurers").json()
    assert len(insurers) == 12
    assert sum(i["product_count"] for i in insurers) == 60
    one = client.get(f"{BASE}/insurers/abhay-life").json()
    assert one["kind"] == "life"
    assert one["claim_settlement_ratio"] == "99.06%"
    assert client.get(f"{BASE}/insurers/nope").status_code == 404

    categories = {c["key"]: c for c in client.get(f"{BASE}/categories").json()}
    assert categories["health"]["product_count"] == 19
    assert categories["motor_car"]["features"][0]["key"] == "claim_settlement_ratio"


# ------------------------------------------------------------------------------ compare
def test_compare_two_health_plans(client, seeded):
    response = client.get(
        f"{BASE}/compare", params={"slugs": "suraksha-arogya-secure,jeevani-arogya-secure"}
    )
    assert response.status_code == 200
    body = response.json()
    assert [p["slug"] for p in body["products"]] == [
        "suraksha-arogya-secure",
        "jeevani-arogya-secure",
    ]
    rows = {r["key"]: r for r in body["rows"]}
    assert rows["indicative_premium"]["best"]  # the cheaper one is highlighted
    assert all(len(r["values"]) == 2 for r in body["rows"])


@pytest.mark.parametrize(
    ("slugs", "status", "code"),
    [
        ("suraksha-arogya-secure", 422, "COMPARE_COUNT"),
        ("suraksha-arogya-secure,suraksha-arogya-secure", 422, "COMPARE_COUNT"),
        ("a,b,c,d,e", 422, "COMPARE_COUNT"),
        ("suraksha-arogya-secure,abhay-life-smart-term", 422, "MIXED_CATEGORIES"),
        ("suraksha-arogya-secure,missing-plan", 404, "PRODUCT_NOT_FOUND"),
    ],
)
def test_compare_errors(client, seeded, slugs, status, code):
    response = client.get(f"{BASE}/compare", params={"slugs": slugs})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


# -------------------------------------------------------------------------------- quote
def test_health_quote(client, seeded):
    response = client.post(
        f"{BASE}/products/suraksha-family-shield/quote",
        json={
            "category": "health",
            "eldest_member_age": 34,
            "adults": 2,
            "children": 1,
            "sum_insured_paise": 10 * LAKH,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["gst_paise"] == 0
    assert body["total_premium_paise"] == sum(line["amount_paise"] for line in body["lines"])
    assert "no-store" not in response.headers.get("Cache-Control", "")  # gateway adds it


def test_motor_quote_with_addon(client, seeded):
    body = client.post(
        f"{BASE}/products/suraksha-car-protect-comprehensive/quote",
        json={
            "category": "motor_car",
            "idv_paise": 6 * LAKH,
            "vehicle_age_years": 2,
            "engine_cc": 1197,
            "ncb_percent": 25,
            "addons": ["roadside_assistance"],
        },
    ).json()
    labels = [line["label"] for line in body["lines"]]
    assert "Own damage" in labels
    assert "No-claim bonus (25%)" in labels
    assert labels[-1] == "GST (18%)"
    assert body["total_premium_paise"] == sum(line["amount_paise"] for line in body["lines"])


def test_term_quote(client, seeded):
    body = client.post(
        f"{BASE}/products/abhay-life-smart-term/quote",
        json={"category": "term_life", "age": 28, "cover_paise": 100 * LAKH, "term_years": 35},
    ).json()
    assert body["total_premium_paise"] > 0
    assert body["valid_until"] > body["quoted_at"]


@pytest.mark.parametrize(
    ("slug", "payload", "code"),
    [
        (
            "suraksha-arogya-secure",
            {"category": "term_life", "age": 30, "cover_paise": 100 * LAKH, "term_years": 30},
            "CATEGORY_MISMATCH",
        ),
        (
            "suraksha-arogya-secure",
            {"category": "health", "eldest_member_age": 70, "sum_insured_paise": 5 * LAKH},
            "AGE_NOT_ELIGIBLE",
        ),
        ("suraksha-arogya-secure", {"category": "pets"}, "VALIDATION_ERROR"),
    ],
)
def test_quote_errors(client, seeded, slug, payload, code):
    response = client.post(f"{BASE}/products/{slug}/quote", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


# ----------------------------------------------------------------------------- security
def test_api_requires_internal_key_but_health_does_not(anonymous_client, seeded):
    assert anonymous_client.get(f"{BASE}/products").status_code == 401
    assert anonymous_client.get("/health").status_code == 200
    assert anonymous_client.get("/ready").json()["checks"] == {"database": "ok"}
