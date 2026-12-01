"""Configuration: the only module that reads environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "payment-service"
    environment: str = "local"
    port: int = 8007
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'payment.db').as_posix()}"
    internal_api_key: SecretStr
    payment_webhook_secret: SecretStr

    order_service_url: str = "http://127.0.0.1:8006"
    webhook_path: str = "/api/v1/internal/payment-events"
    notification_service_url: str = "http://127.0.0.1:8008"

    dispatcher_interval_seconds: float = Field(default=5.0, gt=0)
    max_webhook_attempts: int = Field(default=8, ge=1)

    @field_validator("internal_api_key", "payment_webhook_secret")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
