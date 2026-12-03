"""Configuration: the only module that reads environment variables.

The verifier is the Azure AI Foundry gpt-4.1 deployment (vision), the same AZURE_FOUNDRY_*
settings as claims-service. ID and selfie images go to blob storage; a separate storage
account can be used for KYC (KYC_AZURE_STORAGE_CONNECTION_STRING), else the shared one.
"""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent
SAMPLE_KYC_DIR = REPO_ROOT / "data" / "sample-kyc"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "kyc-service"
    environment: str = "local"
    port: int = 8011
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'kyc.db').as_posix()}"
    internal_api_key: SecretStr

    notification_service_url: str = "http://127.0.0.1:8008"

    # Images: a KYC-only storage account if set, otherwise the shared one (ADR 0021).
    kyc_azure_storage_connection_string: SecretStr = SecretStr("")
    azure_storage_connection_string: SecretStr = SecretStr("")
    blob_container: str = "kyc-documents"
    #: How long the model may read an image through its temporary (SAS) link.
    image_link_minutes: int = Field(default=10, ge=1, le=60)

    azure_foundry_endpoint: str = ""
    azure_foundry_api_key: SecretStr = SecretStr("")
    azure_foundry_model: str = ""
    llm_timeout_seconds: float = Field(default=120.0, gt=0)

    max_image_bytes: int = Field(default=8 * 1024 * 1024, ge=1024)
    #: Images are re-encoded to at most this many pixels on the long side (also strips EXIF).
    max_image_side: int = Field(default=1600, ge=400, le=4000)
    #: A liveness challenge must be answered (selfie uploaded) within this many seconds.
    challenge_seconds: int = Field(default=300, ge=30, le=3600)

    @field_validator("azure_foundry_endpoint")
    @classmethod
    def _openai_v1_base_url(cls, value: str) -> str:
        """Any Foundry / Azure OpenAI URL -> its OpenAI-compatible ``/openai/v1/``."""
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

    @property
    def storage_connection_string(self) -> str:
        kyc = self.kyc_azure_storage_connection_string.get_secret_value().strip()
        return kyc or self.azure_storage_connection_string.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
