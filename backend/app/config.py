"""Application settings loaded from the environment."""
from __future__ import annotations

import os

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
    allowed_origins: str = "http://localhost:5173,http://localhost:3000"

    login_max_failures: int = 5
    login_failure_window_seconds: int = 900

    # inline | external
    job_runner: str = "inline"
    worker_poll_seconds: float = 1.0
    log_level: str = "INFO"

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
