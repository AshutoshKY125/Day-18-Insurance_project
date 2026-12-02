"""Brochures: generated from structured data, deterministic, and consistent with the facts."""

import re

import pytest

from app.domain.enums import RoomRent

pytestmark = pytest.mark.usefixtures("seeded")

INTERNAL = "/api/v1/internal/catalogue/brochures"


def _brochure(client, slug):
    response = client.get(f"/api/v1/catalogue/products/{slug}/brochure")
    assert response.status_code == 200, response.text
    return response.json()


def _all(client):
    response = client.get(INTERNAL)
    assert response.status_code == 200, response.text
    return response.json()


def test_every_product_has_a_rich_brochure(client):
    brochures = _all(client)
    assert len(brochures) == 60
    for b in brochures:
        titles = [s["title"] for s in b["sections"]]
        assert len(titles) >= 4, b["product_slug"]
        numbers = [ln["n"] for s in b["sections"] for ln in s["lines"]]
        assert numbers == list(range(1, len(numbers) + 1))  # continuous line numbers for citations
    health = [b for b in brochures if b["category"] == "health"]
    assert {"Waiting periods", "Co-payment and sub-limits", "Maternity and newborn"} <= {
        s["title"] for s in health[0]["sections"]
    }


def test_brochures_are_deterministic(client):
    first, second = _all(client), _all(client)
    assert [b["content_hash"] for b in first] == [b["content_hash"] for b in second]


def test_brochure_text_states_the_structured_facts(client):
    """The consistency guarantee: what the facts say is what the brochure says."""
    for b in _all(client):
        lines = {k: ln["text"] for s in b["sections"] for ln in s["lines"] for k in ln["keys"]}
        facts = b["facts"]
        if b["category"] != "health":
            continue
        copay = facts["copay_percent"]
        assert ("No co-payment" in lines["copay_percent"]) == (copay == 0)
        if copay:
            assert f"{copay}%" in lines["copay_percent"]
        assert str(facts["initial_waiting_days"]) in lines["initial_waiting_days"] or (
            facts["initial_waiting_days"] == 0
        )
        room = lines["room_rent"]
        assert ("no limit" in room) == (facts["room_rent"] == RoomRent.NO_LIMIT)
        assert ("not covered" in lines["maternity_cover"]) == (not facts["maternity_cover"])
        assert ("not covered" in lines["opd_cover_paise"]) == (facts["opd_cover_paise"] == 0)


def test_motor_brochure_lists_addons_with_their_own_keys(client):
    motor = [
        b for b in _all(client) if b["category"] == "motor_car" and b["plan_type"] != "third_party"
    ]
    b = motor[0]
    keys = {k for s in b["sections"] for ln in s["lines"] for k in ln["keys"]}
    for addon in b["facts"]["all_addons"]:
        assert f"addon:{addon}" in keys


def test_unknown_product_is_404(client):
    assert client.get("/api/v1/catalogue/products/nope/brochure").status_code == 404


def test_rupee_amounts_are_formatted(client):
    b = _all(client)[0]
    text = " ".join(ln["text"] for s in b["sections"] for ln in s["lines"])
    assert re.search(r"₹[\d,]+", text)
