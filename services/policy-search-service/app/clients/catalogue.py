"""Client for catalogue-service, the only source of brochures (never its database)."""

from typing import Any

import httpx

from app.config import Settings
from insurewise_common.errors import DependencyUnavailableError
from insurewise_common.http_clients import build_sync_client

BROCHURES_TIMEOUT = httpx.Timeout(20.0, connect=3.0)  # 60 brochures in one response


class CatalogueClient:
    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.catalogue_service_url
        self._key = settings.internal_api_key.get_secret_value()

    def fetch_brochures(self) -> list[dict[str, Any]]:
        try:
            with build_sync_client(self._base_url, self._key, timeout=BROCHURES_TIMEOUT) as http:
                response = http.get("/api/v1/internal/catalogue/brochures")
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                "catalogue-service did not return brochures.", code="CATALOGUE_UNAVAILABLE"
            ) from exc
