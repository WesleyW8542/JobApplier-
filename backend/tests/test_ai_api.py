"""AI provider API: settings, write-only keys, re-auth gate, checks, test run, usage."""

import logging
from datetime import timedelta

from sqlalchemy import select, update

from app.models.ai import AIProviderConfig
from app.models.base import utcnow
from app.models.user import UserSession
from app.services.ai.base import ProviderKind, ProviderRateLimitedError
from app.services.ai.providers.fake import FakeProvider
from app.services.ai.registry import CATALOG
from app.services.ai.router import AIRouter
from tests.conftest import register

KEY = "sk-test-SYNTHETIC-abcd1234"


def _fake_router(app, scripts: dict[ProviderKind, list]):
    fakes = {k: FakeProvider(k, CATALOG[k].billing_mode, s) for k, s in scripts.items()}
    app.state.ai_router = AIRouter(app.state.settings, app.state.secret_box,
                                   factory=lambda kind, config, key: fakes[kind])
    return fakes


def _expire_reauth(app):
    with app.state.sessionmaker() as db:
        db.execute(update(UserSession).values(last_reauth_at=utcnow() - timedelta(hours=1)))
        db.commit()


def test_requires_login(client):
    assert client.get("/api/ai/providers").status_code == 401
    assert client.post("/api/ai/test-run").status_code == 401


def test_catalog_lists_every_provider(client):
    register(client, "ada@example.com")
    providers = client.get("/api/ai/providers").json()
    kinds = {p["kind"] for p in providers}
    assert kinds == {"claude_code", "codex", "anthropic_api", "openai_api", "gemini_api", "local"}
    anthropic = next(p for p in providers if p["kind"] == "anthropic_api")
    assert anthropic["billing_mode"] == "api_key" and anthropic["needs_api_key"] is True
    assert anthropic["default_model"] == "claude-opus-5-5"
    assert all(p["config"] is None for p in providers)


def test_api_key_is_write_only_encrypted_and_never_logged(client, app, caplog):
    register(client, "ada@example.com")
    # Can't enable an API provider without a key.
    res = client.put("/api/ai/providers/openai_api", json={"enabled": True, "model": "m"})
    assert res.status_code == 422

    caplog.set_level(logging.DEBUG)
    assert client.put("/api/ai/providers/openai_api/api-key",
                      json={"api_key": KEY}).status_code == 204
    res = client.put("/api/ai/providers/openai_api",
                     json={"enabled": True, "model": "test-model"})
    assert res.status_code == 200
    body = res.json()
    assert body["has_api_key"] is True and body["api_key_hint"] == "1234"

    listing = client.get("/api/ai/providers").text
    assert KEY not in listing and "SYNTHETIC" not in listing
    assert KEY not in caplog.text
    with app.state.sessionmaker() as db:
        stored = db.scalar(select(AIProviderConfig.api_key_ciphertext))
        assert stored and KEY.encode() not in stored

    # Removing the key also disables the provider.
    assert client.delete("/api/ai/providers/openai_api/api-key").status_code == 204
    openai_cfg = next(p for p in client.get("/api/ai/providers").json()
                      if p["kind"] == "openai_api")["config"]
    assert openai_cfg["has_api_key"] is False and openai_cfg["enabled"] is False


def test_saving_a_key_needs_recent_password(client, app):
    register(client, "ada@example.com")
    _expire_reauth(app)
    res = client.put("/api/ai/providers/anthropic_api/api-key", json={"api_key": KEY})
    assert res.status_code == 403
    assert res.json()["detail"]["code"] == "reauth_required"
    assert client.post("/api/auth/reauth",
                       json={"password": "correct-horse-battery"}).status_code == 204
    assert client.put("/api/ai/providers/anthropic_api/api-key",
                      json={"api_key": KEY}).status_code == 204


def test_key_validation_and_keyless_providers(client):
    register(client, "ada@example.com")
    assert client.put("/api/ai/providers/openai_api/api-key",
                      json={"api_key": "has spaces in it"}).status_code == 422
    assert client.put("/api/ai/providers/claude_code/api-key",
                      json={"api_key": KEY}).status_code == 422
    assert client.put("/api/ai/providers/nope", json={}).status_code == 404


def test_order_settings_and_model_validation(client):
    register(client, "ada@example.com")
    assert client.put("/api/ai/providers/claude_code", json={"enabled": True}).status_code == 200
    assert client.put("/api/ai/providers/local",
                      json={"enabled": True, "model": "llama3:8b"}).status_code == 200
    assert client.put("/api/ai/providers/local",
                      json={"enabled": True, "model": "bad model; rm"}).status_code == 422
    assert client.put("/api/ai/providers-order",
                      json={"order": ["local", "claude_code"]}).status_code == 204
    configured = [p["kind"] for p in client.get("/api/ai/providers").json() if p["config"]]
    assert configured == ["local", "claude_code"]
    assert client.put("/api/ai/providers-order",
                      json={"order": ["local", "local"]}).status_code == 422

    assert client.get("/api/ai/settings").json() == {"allow_fallback": False,
                                                    "allow_paid_fallback": False,
                                                    "daily_budget_percent": 100,
                                                    "daily_request_cap": 200,
                                                    "requests_today": 0}
    res = client.put("/api/ai/settings", json={"allow_fallback": False, "allow_paid_fallback": True})
    assert res.json()["allow_paid_fallback"] is False  # paid needs fallback on


def test_local_providers_blocked_when_hosted(client, app):
    register(client, "ada@example.com")
    app.state.settings = app.state.settings.model_copy(update={"enable_local_providers": False})
    res = client.put("/api/ai/providers/claude_code", json={"enabled": True})
    assert res.status_code == 422
    cc = next(p for p in client.get("/api/ai/providers").json() if p["kind"] == "claude_code")
    assert cc["available"] is False
    check = client.post("/api/ai/providers/claude_code/check").json()
    assert check["status"] == "unsupported_auth"


def test_check_and_test_run_with_fallback(client, app):
    register(client, "ada@example.com")
    _fake_router(app, {
        ProviderKind.CLAUDE_CODE: [ProviderRateLimitedError("slow")],
        ProviderKind.LOCAL: [{"ok": True, "message": "Good luck!"}],
    })
    client.put("/api/ai/providers/claude_code", json={"enabled": True})
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "llama"})
    client.put("/api/ai/providers-order", json={"order": ["claude_code", "local"]})

    check = client.post("/api/ai/providers/local/check").json()
    assert check == {"status": "connected", "detail": "Fake provider.", "models": ["fake-model"]}

    # Fallback off: the test run reports what happened instead of switching.
    res = client.post("/api/ai/test-run")
    assert res.status_code == 503
    assert res.json()["detail"]["attempts"] == [{"provider": "claude_code", "outcome": "rate_limited"}]

    client.put("/api/ai/settings", json={"allow_fallback": True, "allow_paid_fallback": False})
    _fake_router(app, {
        ProviderKind.CLAUDE_CODE: [ProviderRateLimitedError("slow")],
        ProviderKind.LOCAL: [{"ok": True, "message": "Good luck!"}],
    })
    res = client.post("/api/ai/test-run")
    assert res.status_code == 200, res.text
    assert res.json()["provider"] == "local" and res.json()["output"]["ok"] is True

    usage = client.get("/api/ai/usage").json()
    by_provider = {u["provider"]: u for u in usage["providers"]}
    assert by_provider["claude_code"]["errors_today"] == 2
    assert by_provider["local"]["requests_today"] == 1
    assert usage["switches"][0]["reason"] == "rate_limited"
    assert {e["task"] for e in usage["recent"]} == {"connection_test"}


def test_test_run_without_providers(client):
    register(client, "ada@example.com")
    res = client.post("/api/ai/test-run")
    assert res.status_code == 409


def test_first_settings_reads_can_race_safely(client, app):
    """The AI Providers page loads settings twice on first visit; both must succeed."""
    import threading
    import uuid as uuid_mod

    from app.services.ai import service as ai_service

    user_id = uuid_mod.UUID(register(client, "ada@example.com")["id"])
    first, second = app.state.sessionmaker(), app.state.sessionmaker()
    results: dict[str, object] = {}
    try:
        a = ai_service.get_settings(first, user_id)  # inserted, not yet committed
        # The second insert waits on the first transaction's row, then skips it.
        worker = threading.Thread(
            target=lambda: results.update(b=ai_service.get_settings(second, user_id).id)
        )
        worker.start()
        first.commit()
        worker.join(timeout=10)
        assert results["b"] == a.id
        config_a = ai_service.get_or_create_config(first, user_id, ProviderKind.LOCAL)
        first.commit()
        config_b = ai_service.get_or_create_config(second, user_id, ProviderKind.LOCAL)
        assert config_a.id == config_b.id
    finally:
        first.close()
        second.close()
    assert client.get("/api/ai/settings").status_code == 200
