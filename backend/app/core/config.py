"""Application settings loaded from environment variables (see .env.example)."""

from enum import StrEnum
from functools import lru_cache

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
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Safe default: nothing is ever submitted unless a user explicitly opts in.
    default_operating_mode: OperatingMode = OperatingMode.DRY_RUN

    database_url: str = "postgresql+psycopg://jobapplier:jobapplier@localhost:5432/jobapplier"
    redis_url: str = "redis://localhost:6379/0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
