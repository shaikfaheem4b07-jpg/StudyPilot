"""Application settings loaded from the environment."""
from __future__ import annotations

import os

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def pgvector_enabled_from_env() -> bool:
    """PGVECTOR_ENABLED is read from the environment because the vector column
    type and the migration must agree on it."""
    return os.environ.get("PGVECTOR_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./data/studypilot.db"
    upload_dir: str = "./data/uploads"
    max_upload_bytes: int = 25 * 1024 * 1024

    session_cookie_name: str = "sp_session"
    session_ttl_hours: int = 24
    session_cookie_secure: bool | None = None
    allowed_origins: str = "http://localhost:5173,http://localhost:3000,https://mystudypilot-ai.netlify.app"

    login_max_failures: int = 5
    login_failure_window_seconds: int = 900

    # inline | external
    job_runner: str = "inline"
    worker_poll_seconds: float = 1.0
    log_level: str = "INFO"

    # ---- Phase 2: provider-agnostic AI layer ----
    # Encryption for stored provider keys (API keys are encrypted at rest).
    app_encryption_key: SecretStr = SecretStr("")
    app_encryption_key_id: str = "v1"
    # "oldid:oldkey,olderid:olderkey" for decrypting keys during rotation.
    app_encryption_previous_keys: str = ""

    # Deployment-wide AI defaults from the environment (never from the frontend).
    ai_provider: str = "local_extractive"
    ai_base_url: str = ""
    ai_api_key: SecretStr = SecretStr("")
    ai_chat_model: str = ""
    ai_embedding_provider: str = ""
    ai_embedding_model: str = ""
    ai_embedding_dim: int = 0

    allow_private_provider_urls: bool = False
    ai_request_timeout_seconds: float = 30.0
    ai_max_retries: int = 2
    ai_retry_backoff_seconds: float = 0.5
    ai_circuit_breaker_failures: int = 5
    ai_circuit_breaker_cooldown_seconds: float = 30.0
    ai_rate_limit_per_minute: int = 30
    ai_max_concurrent_per_user: int = 2
    ai_user_monthly_token_cap: int = 0
    ai_user_monthly_spend_cap_usd: float = 0.0
    # JSON: {"model-id": {"input_per_1m": 0.15, "output_per_1m": 0.6}}
    ai_price_table: str = "{}"
    ai_history_max_turns: int = 8

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def cookie_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.is_production

    @property
    def allowed_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def pgvector_enabled(self) -> bool:
        return pgvector_enabled_from_env()
