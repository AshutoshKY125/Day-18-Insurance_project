"""Configuration: the ONLY module that reads environment variables.

Precedence, highest first:
1. real environment variables (Docker, CI, or ``$env:X = ...`` in PowerShell);
2. ``services/auth-service/.env`` (service-specific values);
3. the repo-root ``.env`` (shared secrets created by ``scripts/setup.ps1``);
4. the defaults written below.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve paths from this file, not from the current directory, so the service finds its
# .env files and database no matter where it is started from.
SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Later files override earlier ones; missing files are silently skipped.
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",  # the shared .env has keys meant for other services
    )

    service_name: str = "auth-service"
    environment: str = "local"
    port: int = 8001
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'auth.db').as_posix()}"

    # SecretStr hides the value in repr() and logs: printing settings shows '**********'.
    jwt_secret: SecretStr
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "insurewise-auth"
    jwt_audience: str = "insurewise"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)

    internal_api_key: SecretStr

    # Welcome emails (fire-and-forget: registration never fails because of email).
    notification_service_url: str = "http://127.0.0.1:8008"

    @field_validator("jwt_secret", "internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        # An HMAC key shorter than the hash output (32 bytes for SHA-256) weakens HS256.
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them (reading files on every request would be wasteful)."""
    return Settings()  # type: ignore[call-arg]  # required fields come from env/.env
