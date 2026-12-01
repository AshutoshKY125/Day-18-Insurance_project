"""Synchronous clients for the services order-service depends on.

Each client translates the other service's HTTP answers into OUR domain errors, so the
rest of order-service never handles raw status codes. How each failure is treated is a
business decision:

* catalogue down  -> 503: we cannot sell without a server-side price (essential);
* auth down       -> continue without the email address (only notifications need it);
* payment down    -> keep the order, let the customer retry starting the payment;
* refund failing  -> 503 and change nothing (never mark refunded without the money moving).
"""

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from insurewise_common.errors import (
    DependencyUnavailableError,
    NotFoundError,
    ValidationFailedError,
)
from insurewise_common.headers import IDEMPOTENCY_KEY_HEADER

logger = logging.getLogger(__name__)


def _error_body(response: httpx.Response) -> dict:
    try:
        return response.json().get("error", {})
    except ValueError:
        return {}


class CatalogueClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def quote(self, slug: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._http.post(f"/api/v1/catalogue/products/{slug}/quote", json=body)
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                "Prices are temporarily unavailable. Please try again shortly.",
                code="CATALOGUE_UNAVAILABLE",
            ) from exc
        if response.status_code == 404:
            raise NotFoundError("That product does not exist.", code="PRODUCT_NOT_FOUND")
        if response.status_code == 422:
            # Pass catalogue's own explanation through (e.g. AGE_NOT_ELIGIBLE).
            error = _error_body(response)
            raise ValidationFailedError(
                error.get("message", "The quote details are not valid."),
                code=error.get("code", "QUOTE_REJECTED"),
                details=error.get("details") or {},
            )
        if response.is_error:
            raise DependencyUnavailableError(code="CATALOGUE_UNAVAILABLE")
        return response.json()


class AuthClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        try:
            response = self._http.get(f"/api/v1/internal/users/{user_id}")
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            logger.warning(
                "buyer lookup failed", extra={"user_id": user_id, "error": type(exc).__name__}
            )
            return None


class PaymentClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def create_intent(self, body: dict[str, Any], idempotency_key: str) -> dict[str, Any] | None:
        try:
            response = self._http.post(
                "/api/v1/internal/payments/intents",
                json=body,
                headers={IDEMPOTENCY_KEY_HEADER: idempotency_key},
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            logger.warning("payment intent failed", extra={"error": type(exc).__name__})
            return None

    def cancel_intent(self, intent_id: str) -> None:
        try:
            self._http.post(
                f"/api/v1/internal/payments/intents/{intent_id}/cancel"
            ).raise_for_status()
        except httpx.HTTPError as exc:  # best effort: the order is cancelled either way
            logger.warning(
                "intent cancel failed", extra={"intent": intent_id, "error": type(exc).__name__}
            )

    def refund(
        self, intent_id: str, amount_paise: int, reason: str, idempotency_key: str
    ) -> dict[str, Any]:
        try:
            response = self._http.post(
                f"/api/v1/internal/payments/intents/{intent_id}/refunds",
                json={"amount_paise": amount_paise, "reason": reason},
                headers={IDEMPOTENCY_KEY_HEADER: idempotency_key},
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                "The refund could not be processed right now. Nothing was changed; "
                "please try again.",
                code="REFUND_UNAVAILABLE",
            ) from exc


@dataclass
class Clients:
    catalogue: CatalogueClient
    auth: AuthClient
    payments: PaymentClient
