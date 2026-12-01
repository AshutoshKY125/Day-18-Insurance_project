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

    service_name: str = "coverage-advisor-service"
    environment: str = "local"
    port: int = 8005
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'advisor.db').as_posix()}"
    internal_api_key: SecretStr

    catalogue_service_url: str = "http://127.0.0.1:8002"
    suggestions_timeout_seconds: float = Field(default=4.0, gt=0, le=30)
    suggestions_per_category: int = Field(default=3, ge=1, le=10)
    # After this many failed suggestion attempts in a row, stop calling catalogue-service
    # for breaker_reset_seconds (circuit breaker), then try once again.
    breaker_failure_threshold: int = Field(default=2, ge=1)
    breaker_reset_seconds: float = Field(default=30.0, gt=0)

    @field_validator("internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
