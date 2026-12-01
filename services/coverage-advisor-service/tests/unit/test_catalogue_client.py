"""The catalogue client against a fake catalogue-service (respx), incl. failures."""

import asyncio

import httpx
import respx

from app.clients.catalogue import PRODUCTS, CatalogueClient
from app.domain.planner import build_plan
from app.services.advice import UNAVAILABLE_NOTE, with_suggestions
from insurewise_common.circuit_breaker import BreakerState, CircuitBreaker
from tests.conftest import LAKH, profile

BASE = "http://catalogue.test"


def product(slug: str, max_cover: int = 1_000 * LAKH, min_cover: int = 25 * LAKH) -> dict:
    return {
        "slug": slug,
        "name": slug.title(),
        "min_cover_paise": min_cover,
        "max_cover_paise": max_cover,
        "insurer": {"name": "Abhay Life Insurance", "claim_settlement_ratio": "99.06%"},
    }


def run(coro):
    return asyncio.run(coro)


def _client() -> CatalogueClient:
    return CatalogueClient(httpx.AsyncClient(base_url=BASE), per_category=2)


@respx.mock(base_url=BASE, assert_all_called=False)
def test_term_suggestions_are_the_cheapest_eligible_quotes(respx_mock):
    respx_mock.get(PRODUCTS).mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    product("a"),
                    product("b"),
                    product("c"),
                    product("small", max_cover=100 * LAKH),
                ]
            },
        )
    )
    respx_mock.post(f"{PRODUCTS}/a/quote").mock(
        return_value=httpx.Response(200, json={"total_premium_paise": 3_000_000})
    )
    respx_mock.post(f"{PRODUCTS}/b/quote").mock(
        return_value=httpx.Response(200, json={"total_premium_paise": 1_000_000})
    )
    # 422: this plan doesn't accept this person. Normal, skipped silently.
    respx_mock.post(f"{PRODUCTS}/c/quote").mock(return_value=httpx.Response(422, json={}))
    small = respx_mock.post(f"{PRODUCTS}/small/quote")

    plan = build_plan(profile())
    result = run(_client().suggest_term(profile(), plan.life))

    assert [s.slug for s in result] == ["b", "a"]  # cheapest first
    assert result[0].annual_premium_display == "₹10,000/year"
    assert not small.called  # cover above the product's maximum: no request made
    body = respx_mock.calls[1].request.content
    assert b'"cover_paise":1700000000' in body and b'"term_years":31' in body


@respx.mock(base_url=BASE, assert_all_called=False)
def test_a_failing_quote_does_not_sink_the_others(respx_mock):
    respx_mock.get(PRODUCTS).mock(
        return_value=httpx.Response(200, json={"items": [product("a"), product("b")]})
    )
    respx_mock.post(f"{PRODUCTS}/a/quote").mock(return_value=httpx.Response(500))
    respx_mock.post(f"{PRODUCTS}/b/quote").mock(
        return_value=httpx.Response(200, json={"total_premium_paise": 5})
    )
    result = run(_client().suggest_term(profile(), build_plan(profile()).life))
    assert [s.slug for s in result] == ["b"]


@respx.mock(base_url=BASE, assert_all_called=False)
def test_health_quote_body(respx_mock):
    # Health plans start at a few lakh (the default 25 lakh minimum would exclude Rs 20 lakh).
    health_product = product("h", max_cover=100 * LAKH, min_cover=5 * LAKH)
    respx_mock.get(PRODUCTS).mock(
        return_value=httpx.Response(200, json={"items": [health_product]})
    )
    quote = respx_mock.post(f"{PRODUCTS}/h/quote").mock(
        return_value=httpx.Response(200, json={"total_premium_paise": 2_000_000})
    )
    run(_client().suggest_health(profile(), build_plan(profile()).health))
    assert respx_mock.calls[0].request.url.params["plan_type"] == "family_floater"
    sent = quote.calls.last.request.content
    assert (
        b'"adults":2' in sent
        and b'"children":1' in sent
        and b'"sum_insured_paise":200000000' in sent
    )


def test_no_life_need_means_no_term_request():
    single = profile(has_spouse=False, children_ages=[], home_loan_paise=0)
    assert run(_client().suggest_term(single, build_plan(single).life)) == []


@respx.mock(base_url=BASE)
def test_catalogue_down_degrades_gracefully(respx_mock):
    respx_mock.get(PRODUCTS).mock(side_effect=httpx.ConnectError("refused"))
    plan = run(with_suggestions(build_plan(profile()), profile(), _client(), timeout_seconds=2))
    assert plan.suggestions.available is False
    assert plan.suggestions.note == UNAVAILABLE_NOTE
    assert plan.life.recommended_cover_paise == 170 * LAKH  # the plan itself is intact


def test_breaker_skips_calls_after_repeated_failures():
    class Down:
        calls = 0

        async def suggest_term(self, *_):
            Down.calls += 1
            raise httpx.ConnectError("refused")

        async def suggest_health(self, *_):
            return []

    breaker = CircuitBreaker(failure_threshold=2, reset_timeout_seconds=30)
    for _ in range(5):
        plan = run(with_suggestions(build_plan(profile()), profile(), Down(), 2, breaker))
        assert plan.suggestions.available is False
    assert Down.calls == 2  # calls 3-5 were refused instantly by the open breaker
    assert breaker.state is BreakerState.OPEN


def test_slow_catalogue_hits_the_overall_budget():
    class Slow:
        async def suggest_term(self, *_):
            await asyncio.sleep(5)

        async def suggest_health(self, *_):
            return []

    plan = run(with_suggestions(build_plan(profile()), profile(), Slow(), timeout_seconds=0.05))
    assert plan.suggestions.available is False
