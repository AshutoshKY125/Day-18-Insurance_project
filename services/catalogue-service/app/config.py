"""Configuration: the only module that reads environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent
FIXTURES_DIR = REPO_ROOT / "data" / "fixtures"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "catalogue-service"
    environment: str = "local"
    port: int = 8002
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'catalogue.db').as_posix()}"
    internal_api_key: SecretStr

    cache_max_age_seconds: int = Field(default=300, ge=0, le=86_400)
    quote_validity_hours: int = Field(default=24, ge=1, le=168)

    @field_validator("internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
