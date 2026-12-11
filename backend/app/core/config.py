"""Application settings loaded from environment variables (see .env.example)."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class OperatingMode(StrEnum):
    """Submission mode. Each user picks one (M17), capped by ``max_operating_mode``."""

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
    # The most a user may choose (M17). Autonomous needs the server owner to raise this AND
    # the user to opt in with a password check. Submissions only reach the practice portal.
    max_operating_mode: OperatingMode = OperatingMode.REVIEW
    # Off: applications are filled and "submitted" on local copies of each employer's form
    # (Greenhouse, Lever, Ashby, Workday) and nothing leaves this machine. On: the same runs
    # use the employer's real system. Only the server owner turns this on (D37).
    employer_submission: bool = False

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
    # Per-IP limits on unauthenticated endpoints (M17), on top of the per-account lockout.
    login_ip_limit: int = 20  # attempts per 10 minutes
    register_ip_limit: int = 10  # accounts per hour

    # --- Documents ---
    # Uploaded files live outside the repo by default (gitignored storage/ at repo root).
    storage_dir: Path = Path(__file__).resolve().parents[3] / "storage"
    max_upload_bytes: int = 10 * 1024 * 1024

    # --- Secrets at rest (AI provider API keys now, the credential vault in M10) ---
    # Base64 of 32 random bytes. Kept outside the database (D8). In development, when unset,
    # a key file is created under the gitignored secrets/ folder; production requires it.
    secrets_key: SecretStr | None = None
    vault_master_key: SecretStr | None = None
    secrets_key_file: Path = Path(__file__).resolve().parents[3] / "secrets" / "app.key"

    # --- Email OAuth ---
    email_oauth_origin: str = "http://localhost:3000"
    gmail_client_id: str | None = None
    gmail_client_secret: SecretStr | None = None
    outlook_client_id: str | None = None
    outlook_client_secret: SecretStr | None = None

    # --- AI providers ---
    # Local CLI providers (Claude Code, Codex) and local models use software installed on
    # this machine with the user's own login. Never offered by a hosted deployment (D5, D6).
    enable_local_providers: bool | None = None  # None = on except in production
    claude_code_path: str | None = None  # default: found on PATH
    codex_path: str | None = None
    # AI requests per user per day at 100% on the AI Providers usage slider.
    ai_daily_request_budget: int = 200
    ollama_url: str = "http://127.0.0.1:11434"
    ai_request_timeout_seconds: float = 120.0

    # --- Background automation (M14) ---
    automation_paused: bool = False  # global emergency stop: the worker claims nothing
    worker_poll_seconds: float = 2.0
    worker_lease_seconds: int = 900  # a task running longer than this is presumed crashed

    # --- Reports and alerts (M15) ---
    # Optional outgoing mail. Without SMTP_HOST, reports stay in the in-app outbox.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_starttls: bool = True  # STARTTLS on 587; set false only with smtp_ssl or localhost
    smtp_ssl: bool = False  # implicit TLS (usually port 465)
    app_url: str = "http://localhost:3000"  # links in reports point here

    @property
    def cookie_secure(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @property
    def local_providers_enabled(self) -> bool:
        if self.enable_local_providers is not None:
            return self.enable_local_providers
        return self.environment is not Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
