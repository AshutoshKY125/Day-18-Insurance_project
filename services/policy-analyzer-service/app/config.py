"""Configuration: the only module that reads environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent.parent
SAMPLE_PDF_DIR = REPO_ROOT / "data" / "sample-policies"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", SERVICE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "policy-analyzer-service"
    environment: str = "local"
    port: int = 8003
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(SERVICE_DIR / 'analyzer.db').as_posix()}"
    internal_api_key: SecretStr

    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    max_pages: int = Field(default=60, ge=1, le=500)
    # Extracted text cap: protects memory if a small PDF expands into huge text.
    max_text_chars: int = Field(default=1_500_000, ge=10_000)
    max_concurrent_analyses: int = Field(default=4, ge=1, le=64)
    busy_wait_seconds: float = Field(default=5.0, ge=0)

    # File storage for originals that logged-in users choose to keep. Azure Blob Storage or
    # Azurite ("UseDevelopmentStorage=true"); empty = switched off (reports still work).
    azure_storage_connection_string: SecretStr = SecretStr("")
    blob_container: str = "policy-uploads"

    @field_validator("internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
