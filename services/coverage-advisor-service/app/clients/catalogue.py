"""Client for catalogue-service: find matching products and price them for this person.

Called service-to-service (directly, with ``X-Internal-Key``), NOT through the public
gateway: internal traffic should not count against user rate limits or depend on
public routing rules.
"""

import asyncio
import logging
from typing import Any

import httpx

from app.domain.planner import lakh_text
from app.schemas import HealthPlan, LifePlan, ProductSuggestion, ProfileIn

logger = logging.getLogger(__name__)

PRODUCTS = "/api/v1/catalogue/products"
CANDIDATES = 8  # products to quote; the cheapest `per_category` are suggested


class CatalogueClient:
    def __init__(self, http: httpx.AsyncClient, per_category: int = 3) -> None:
        self._http = http
        self._per_category = per_category

    async def _candidates(self, category: str, plan_type: str) -> list[dict[str, Any]]:
        response = await self._http.get(
            PRODUCTS,
            params={
                "category": category,
                "plan_type": plan_type,
                "sort": "claim_ratio",  # start from insurers that pay claims reliably
                "page_size": CANDIDATES,
            },
        )
        response.raise_for_status()
        return response.json()["items"]

    async def _quote(self, product: dict[str, Any], body: dict[str, Any]) -> ProductSuggestion:
        response = await self._http.post(f"{PRODUCTS}/{product['slug']}/quote", json=body)
        response.raise_for_status()
        total = response.json()["total_premium_paise"]
        return ProductSuggestion(
            slug=product["slug"],
            name=product["name"],
            insurer_name=product["insurer"]["name"],
            claim_settlement_ratio=product["insurer"]["claim_settlement_ratio"],
            annual_premium_paise=total,
            annual_premium_display=f"{lakh_text(total)}/year",
        )

    async def _best(self, products: list[dict], body_for: Any) -> list[ProductSuggestion]:
        """Quote all candidates CONCURRENTLY and keep the cheapest ones.

        ``asyncio.gather`` starts every request at once, so 8 quotes take about as long as
        the slowest one instead of the sum of all 8. ``return_exceptions=True`` makes one
        failed quote (e.g. 422: age not eligible for that plan) a value in the results
        instead of an exception that cancels the others.
        """
        eligible = [(p, body) for p in products if (body := body_for(p)) is not None]
        results = await asyncio.gather(
            *(self._quote(p, body) for p, body in eligible), return_exceptions=True
        )
        quotes = []
        for (product, _), result in zip(eligible, results, strict=True):
            if isinstance(result, ProductSuggestion):
                quotes.append(result)
            elif isinstance(result, httpx.HTTPStatusError) and result.response.status_code < 500:
                continue  # this product doesn't fit this person: normal, skip it
            elif isinstance(result, BaseException):
                logger.warning(
                    "quote failed", extra={"slug": product["slug"], "error": type(result).__name__}
                )
        quotes.sort(key=lambda q: q.annual_premium_paise)
        return quotes[: self._per_category]

    async def suggest_term(self, profile: ProfileIn, life: LifePlan) -> list[ProductSuggestion]:
        if not life.needed:
            return []
        products = await self._candidates("term_life", "level_term")

        def body(product: dict) -> dict | None:
            if (
                not product["min_cover_paise"]
                <= life.recommended_cover_paise
                <= product["max_cover_paise"]
            ):
                return None  # skip without a network call
            return {
                "category": "term_life",
                "age": profile.age,
                "cover_paise": life.recommended_cover_paise,
                "term_years": life.term_years,
                "smoker": profile.smoker,
            }

        return await self._best(products, body)

    async def suggest_health(
        self, profile: ProfileIn, health: HealthPlan
    ) -> list[ProductSuggestion]:
        family = profile.has_spouse or bool(profile.children_ages)
        products = await self._candidates("health", "family_floater" if family else "individual")

        def body(product: dict) -> dict | None:
            cover = health.family_cover_paise
            if not product["min_cover_paise"] <= cover <= product["max_cover_paise"]:
                return None
            return {
                "category": "health",
                "eldest_member_age": profile.age,
                "adults": 1 + int(profile.has_spouse),
                "children": min(len(profile.children_ages), 4),
                "sum_insured_paise": cover,
            }

        return await self._best(products, body)
