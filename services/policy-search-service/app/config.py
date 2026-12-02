"""Configuration: the only module that reads environment variables.

Provider selection happens here (ADR 0016):
* chat model: Azure AI Foundry when AZURE_FOUNDRY_ENDPOINT/API_KEY/MODEL are set, else none
  (the service then works with rules, templates and extractive answers);
* embeddings: Foundry when AZURE_FOUNDRY_EMBEDDING_MODEL is set, else a free local model;
* vector store: VECTOR_STORE=chroma (local) or azure_ai_search (planned adapter).
"""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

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

    service_name: str = "policy-search-service"
    environment: str = "local"
    port: int = 8009
    log_level: str = "INFO"

    internal_api_key: SecretStr
    catalogue_service_url: str = "http://127.0.0.1:8002"

    # Azure AI Foundry, OpenAI-compatible /v1 endpoint, e.g.
    # https://<resource>.services.ai.azure.com/openai/v1/
    azure_foundry_endpoint: str = ""
    azure_foundry_api_key: SecretStr = SecretStr("")
    azure_foundry_model: str = ""  # chat deployment, e.g. gpt-oss-120b
    azure_foundry_embedding_model: str = ""  # optional; empty = free local embeddings
    # Sent only when set (reasoning models such as gpt-oss accept low/medium/high).
    azure_foundry_reasoning_effort: str = ""
    llm_timeout_seconds: float = Field(default=45.0, gt=0)

    vector_store: str = "chroma"
    data_dir: Path = SERVICE_DIR / "data"  # chroma files + brochure facts (derived, rebuildable)

    default_results: int = Field(default=5, ge=1, le=20)
    max_query_chars: int = Field(default=300, ge=20)

    @field_validator("azure_foundry_endpoint")
    @classmethod
    def _openai_v1_base_url(cls, value: str) -> str:
        """Accept any Foundry/Azure OpenAI URL and return its OpenAI-compatible ``/openai/v1/``.

        The Foundry portal shows several URLs; the *project* endpoint
        (``.../api/projects/<name>``) does not serve chat completions, which is easy to paste
        by mistake. Only the scheme + host matter, so we rebuild the path ourselves.
        """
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
