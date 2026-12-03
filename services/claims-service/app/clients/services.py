"""Synchronous clients for the services claims-service depends on.

* order-service (essential): a claim is checked against the policy's facts, so if they
  cannot be read the claim cannot be created (503).
* catalogue-service (enrichment): the policy wording lets the model cite policy terms. If it
  is unavailable the assessment runs without it and says so.
"""

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from insurewise_common.errors import DependencyUnavailableError, NotFoundError

logger = logging.getLogger(__name__)


class OrderClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def policy(self, order_id: str) -> dict[str, Any]:
        try:
            response = self._http.get(f"/api/v1/internal/policies/{order_id}")
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                "Policy details are temporarily unavailable. Please try again shortly.",
                code="ORDERS_UNAVAILABLE",
            ) from exc
        if response.status_code == 404:
            raise NotFoundError("Policy not found.", code="POLICY_NOT_FOUND")
        if response.is_error:
            raise DependencyUnavailableError(code="ORDERS_UNAVAILABLE")
        return response.json()


class CatalogueClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def brochure(self, slug: str) -> dict[str, Any] | None:
        try:
            response = self._http.get(f"/api/v1/catalogue/products/{slug}/brochure")
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            logger.warning(
                "brochure unavailable", extra={"slug": slug, "error": type(exc).__name__}
            )
            return None


@dataclass
class Clients:
    orders: OrderClient
    catalogue: CatalogueClient
