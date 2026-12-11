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


def test_private_readiness_shows_real_worker_and_owner_configuration(app, client):
    import uuid
    from datetime import timedelta

    from app.models.base import utcnow
    from app.models.email import EmailConnection
    from app.services.automation.service import heartbeat
    from tests.conftest import make_client, register

    assert client.get("/api/system/readiness").status_code == 401
    owner = uuid.UUID(register(client, "ada@example.com")["id"])
    other = make_client(app)
    register(other, "other@example.com")
    assert client.get("/api/system/readiness").json()["components"]["task_queue"] == "offline"
    assert client.put(
        "/api/ai/providers/local", json={"enabled": True, "model": "practice"}
    ).is_success

    with app.state.sessionmaker() as db:
        db.add(
            EmailConnection(
                user_id=owner,
                provider="gmail",
                mailbox="practice@example.com",
                subject_id="practice",
                token_ciphertext=b"synthetic",
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        heartbeat(db, "test-worker")
    result = client.get("/api/system/readiness").json()["components"]
    assert result["task_queue"] == "ok"
    assert result["ai_providers"] == "configured"
    assert result["email"] == "connected"
    result = other.get("/api/system/readiness").json()["components"]
    assert result["ai_providers"] == result["email"] == "not_configured"
