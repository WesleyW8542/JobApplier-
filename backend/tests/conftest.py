import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import Environment, Settings
from app.main import create_app
from app.models import Base

# A separate database so tests never touch development data.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://jobapplier:change-me-local-only@127.0.0.1:5432/jobapplier_test",
)
BACKEND_DIR = Path(__file__).resolve().parents[1]
ORIGIN = "http://localhost:3000"
# Synthetic, test-only: base64 of 32 bytes 0x01..0x20.
TEST_SECRETS_KEY = "AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA="


def _ensure_database(url: str) -> None:
    parsed = make_url(url)
    admin = create_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": parsed.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def migrated_db() -> str:
    """Create the test DB and build the schema through the real Alembic migrations."""
    _ensure_database(TEST_DATABASE_URL)
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    engine.dispose()

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(cfg, "head")
    return TEST_DATABASE_URL


@pytest.fixture
def settings(migrated_db: str, tmp_path: Path) -> Settings:
    # _env_file=None: tests never read a developer's real .env
    return Settings(
        _env_file=None,
        environment=Environment.TEST,
        log_json=False,
        database_url=migrated_db,
        cors_origins=[ORIGIN],
        storage_dir=tmp_path / "storage",  # uploads never touch the real storage folder
        secrets_key=TEST_SECRETS_KEY,  # never the developer's key file
        secrets_key_file=tmp_path / "secrets" / "app.key",
        enable_local_providers=True,
    )


@pytest.fixture
def app(settings: Settings):
    app = create_app(settings)
    yield app
    # Clean slate for the next test.
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with app.state.engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    app.state.engine.dispose()


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app, base_url="http://localhost:8000") as c:
        yield c


def make_client(app) -> TestClient:
    """An independent browser: its own cookie jar."""
    return TestClient(app, base_url="http://localhost:8000")


def register(client: TestClient, email: str, password: str = "correct-horse-battery") -> dict:
    res = client.post("/api/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()
