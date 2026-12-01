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

    service_name: str = "notification-service"
    environment: str = "local"
    port: int = 8008
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'notification.db').as_posix()}"
    internal_api_key: SecretStr

    outbox_dir: Path = SERVICE_DIR / "outbox"
    # .example is a reserved domain (RFC 2606): it can never belong to a real company.
    mail_from: str = "InsureWise <no-reply@insurewise.example>"

    @field_validator("internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
