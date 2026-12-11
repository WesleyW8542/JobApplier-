import pytest
from fastapi.testclient import TestClient

from app.core.config import Environment, Settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: tests never read a developer's real .env
    return Settings(_env_file=None, environment=Environment.TEST, log_json=False)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
