"""Configuration: the only module that reads environment variables.

The claim assessor uses the Azure AI Foundry chat model (the same AZURE_FOUNDRY_* settings as
policy-search-service). Without them claims are still accepted and checked by the rules, and
the assessment says that the model is not configured (ADR 0020).
"""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent
SAMPLE_CLAIMS_DIR = REPO_ROOT / "data" / "sample-claims"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "claims-service"
    environment: str = "local"
    port: int = 8010
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'claims.db').as_posix()}"
    internal_api_key: SecretStr

    order_service_url: str = "http://127.0.0.1:8006"
    catalogue_service_url: str = "http://127.0.0.1:8002"
    notification_service_url: str = "http://127.0.0.1:8008"

    # Proof documents: Azure Blob Storage or Azurite ("UseDevelopmentStorage=true").
    # Empty = documents are rejected (a claim cannot be checked without its proofs).
    azure_storage_connection_string: SecretStr = SecretStr("")
    blob_container: str = "claim-documents"

    # Azure AI Foundry, OpenAI-compatible /v1 endpoint (same keys as policy-search-service).
    azure_foundry_endpoint: str = ""
    azure_foundry_api_key: SecretStr = SecretStr("")
    azure_foundry_model: str = ""
    llm_timeout_seconds: float = Field(default=120.0, gt=0)

    max_document_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    max_documents: int = Field(default=10, ge=1, le=30)
    max_pages_per_document: int = Field(default=20, ge=1, le=200)
    # Text sent to the model is capped so one claim cannot blow the token budget.
    max_chars_per_document: int = Field(default=12_000, ge=1_000)
    max_chars_total: int = Field(default=60_000, ge=5_000)

    @field_validator("azure_foundry_endpoint")
    @classmethod
    def _openai_v1_base_url(cls, value: str) -> str:
        """Any Foundry / Azure OpenAI URL -> its OpenAI-compatible ``/openai/v1/`` base."""
        value = value.strip()
        if not value:
            return ""
        parts = urlsplit(value)
        if not parts.scheme or not parts.netloc:
            raise ValueError("must be a full https URL from the Azure AI Foundry portal")
        return f"{parts.scheme}://{parts.netloc}/openai/v1/"

    @field_validator("internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value

    @property
    def llm_enabled(self) -> bool:
        return bool(
            self.azure_foundry_endpoint
            and self.azure_foundry_api_key.get_secret_value()
            and self.azure_foundry_model
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
