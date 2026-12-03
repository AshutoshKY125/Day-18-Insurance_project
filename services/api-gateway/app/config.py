"""Gateway configuration (see auth-service/app/config.py for the precedence rules)."""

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

    service_name: str = "api-gateway"
    environment: str = "local"
    port: int = 8000
    log_level: str = "INFO"

    # Must match auth-service, which signs the tokens.
    jwt_secret: SecretStr
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "insurewise-auth"
    jwt_audience: str = "insurewise"
    jwt_leeway_seconds: int = 10  # tolerate small clock differences between machines

    internal_api_key: SecretStr

    # Upstream services. Each route in app/routing.py names one of these by key.
    auth_service_url: str = "http://127.0.0.1:8001"
    catalogue_service_url: str = "http://127.0.0.1:8002"
    vehicle_service_url: str = "http://127.0.0.1:8004"
    analyzer_service_url: str = "http://127.0.0.1:8003"
    advisor_service_url: str = "http://127.0.0.1:8005"
    order_service_url: str = "http://127.0.0.1:8006"
    payment_service_url: str = "http://127.0.0.1:8007"
    notification_service_url: str = "http://127.0.0.1:8008"
    search_service_url: str = "http://127.0.0.1:8009"
    claims_service_url: str = "http://127.0.0.1:8010"
    kyc_service_url: str = "http://127.0.0.1:8011"

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Set (e.g. redis://redis:6379/0 in Docker) to share rate-limit counters between gateway
    # replicas. Unset = in-process counters, which is right for a single local process.
    redis_url: str | None = None
    # Kept short on purpose: a slow Redis must not slow every request (we fall back instead).
    redis_timeout_seconds: float = Field(default=0.25, gt=0)

    rate_limit_default_per_minute: int = Field(default=120, ge=1)
    rate_limit_auth_per_minute: int = Field(default=10, ge=1)
    rate_limit_lookup_per_minute: int = Field(default=30, ge=1)
    rate_limit_upload_per_minute: int = Field(default=10, ge=1)
    rate_limit_payment_per_minute: int = Field(default=20, ge=1)
    rate_limit_ai_per_minute: int = Field(default=30, ge=1)

    upstream_timeout_seconds: float = Field(default=10.0, gt=0)
    # PDF analysis is CPU-heavy and may queue behind other uploads (see the analyser's
    # concurrency gate), so it gets a longer budget than quick lookups.
    analyzer_timeout_seconds: float = Field(default=30.0, gt=0)
    # Smart search may make two LLM calls (understanding + summaries) per request.
    search_timeout_seconds: float = Field(default=60.0, gt=0)
    # 12 MiB: room for a 10 MB policy PDF plus multipart overhead (Phase 4).
    max_body_bytes: int = Field(default=12 * 1024 * 1024, ge=1024)
    # Append-only record of every admin request (ADR 0022). Docker mounts a volume here.
    admin_audit_path: Path = SERVICE_DIR / "audit" / "admin-access.jsonl"

    @field_validator("jwt_secret", "internal_api_key")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters; run scripts/setup.ps1")
        return value

    def upstream_urls(self) -> dict[str, str]:
        """Map of upstream key -> base URL, used to build one HTTP client per service."""
        return {
            "auth": self.auth_service_url,
            "catalogue": self.catalogue_service_url,
            "vehicles": self.vehicle_service_url,
            "analyzer": self.analyzer_service_url,
            "advisor": self.advisor_service_url,
            "orders": self.order_service_url,
            "payments": self.payment_service_url,
            "notifications": self.notification_service_url,
            "search": self.search_service_url,
            "claims": self.claims_service_url,
            "kyc": self.kyc_service_url,
        }

    def upstream_timeout(self, name: str) -> float:
        """Read/write timeout per upstream: one slow service gets a bigger budget without
        making every other call wait longer before failing."""
        slow = {"analyzer": self.analyzer_timeout_seconds, "search": self.search_timeout_seconds}
        return slow.get(name, self.upstream_timeout_seconds)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
