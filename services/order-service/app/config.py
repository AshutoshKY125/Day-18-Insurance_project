"""Configuration: the only module that reads environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "order-service"
    environment: str = "local"
    port: int = 8006
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'order.db').as_posix()}"
    internal_api_key: SecretStr
    payment_webhook_secret: SecretStr

    catalogue_service_url: str = "http://127.0.0.1:8002"
    auth_service_url: str = "http://127.0.0.1:8001"
    payment_service_url: str = "http://127.0.0.1:8007"
    notification_service_url: str = "http://127.0.0.1:8008"

    # Where issued policy documents are kept: Azure Blob Storage or Azurite
    # ("UseDevelopmentStorage=true"). Empty = not stored (rendered on every download).
    azure_storage_connection_string: SecretStr = SecretStr("")
    blob_container: str = "policy-documents"

    @field_validator("internal_api_key", "payment_webhook_secret")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
