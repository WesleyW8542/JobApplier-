from app.core.config import OperatingMode, Settings


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_request_id_is_generated_and_echoed(client):
    res = client.get("/api/health")
    assert len(res.headers["x-request-id"]) == 32

    res = client.get("/api/health", headers={"x-request-id": "abc123"})
    assert res.headers["x-request-id"] == "abc123"


def test_unsafe_request_id_is_replaced(client):
    res = client.get("/api/health", headers={"x-request-id": "bad id\nInjected: 1"})
    assert res.headers["x-request-id"] != "bad id\nInjected: 1"


def test_system_info_defaults_to_dry_run(client):
    body = client.get("/api/system/info").json()
    assert body["default_operating_mode"] == "dry_run"
    assert body["components"]["api"] == "ok"


def test_default_mode_is_dry_run_without_env():
    assert Settings(_env_file=None).default_operating_mode is OperatingMode.DRY_RUN
