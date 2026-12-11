"""Application settings loaded from environment variables (see .env.example)."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class OperatingMode(StrEnum):
    """Global application submission mode. Per-user overrides arrive in a later milestone."""

    DRY_RUN = "dry_run"
    REVIEW = "review"
    AUTONOMOUS = "autonomous"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    log_json: bool = True

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Safe default: nothing is ever submitted unless a user explicitly opts in.
    default_operating_mode: OperatingMode = OperatingMode.DRY_RUN

    # Defaults match docker-compose.yml / .env.example for local development only.
    database_url: str = (
        "postgresql+psycopg://jobapplier:change-me-local-only@127.0.0.1:5432/jobapplier"
    )
    redis_url: str = "redis://127.0.0.1:6379/0"

    # --- Sessions (our own app login) ---
    session_cookie_name: str = "ja_session"
    session_ttl_hours: int = 24 * 14
    # Sensitive operations (reveal/export credentials, delete account) need a password
    # re-entry within this window.
    reauth_window_minutes: int = 5
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    # --- Documents ---
    # Uploaded files live outside the repo by default (gitignored storage/ at repo root).
    storage_dir: Path = Path(__file__).resolve().parents[3] / "storage"
    max_upload_bytes: int = 10 * 1024 * 1024

    @property
    def cookie_secure(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
