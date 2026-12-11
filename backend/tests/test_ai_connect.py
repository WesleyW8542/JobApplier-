"""Simple AI setup: "Log in" for Claude Code / Codex, bundled CLIs, and the daily budget."""

import os
import uuid
from pathlib import Path

import pytest

from app.models.ai import AIUsageEvent
from app.services.ai import login
from app.services.ai import service as ai
from app.services.ai.base import ProviderKind, ProviderNotInstalledError, ProviderStatus
from app.services.ai.providers.cli import find_bundled
from tests.conftest import register
from tests.test_ai_api import _fake_router

OK = {"ok": True, "message": "Good luck!"}


@pytest.fixture
def launched(monkeypatch):
    """Records sign-ins instead of opening a real CLI window."""
    calls: list[ProviderKind] = []
    monkeypatch.setattr(login, "start_login", lambda kind, executable: calls.append(kind) or True)
    return calls


def test_find_bundled_prefers_the_newest_editor_copy(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    old = tmp_path / ".vscode/extensions/anthropic.claude-code-1.0.0/resources/native-binary"
    new = tmp_path / ".cursor/extensions/anthropic.claude-code-2.0.0/resources/native-binary"
    for folder, mtime in ((old, 1_000), (new, 2_000)):
        folder.mkdir(parents=True)
        (folder / "claude").write_text("")
        os.utime(folder / "claude", (mtime, mtime))
    assert find_bundled("claude", tmp_path) == str(new / "claude")
    assert find_bundled("codex", tmp_path) is None


def test_log_in_connects_when_already_signed_in(client, app, launched):
    register(client, "ada@example.com")
    _fake_router(app, {ProviderKind.CLAUDE_CODE: [OK]})
    result = client.post("/api/ai/providers/claude_code/connect").json()
    assert result["status"] == "connected" and launched == []
    claude = next(p for p in client.get("/api/ai/providers").json() if p["kind"] == "claude_code")
    assert claude["config"]["enabled"] is True
    assert client.post("/api/ai/test-run").json()["provider"] == "claude_code"


@pytest.mark.parametrize("action", ["check", "connect"])
def test_provider_config_is_committed_before_sign_in_check(client, app, action):
    user = register(client, "ada@example.com")
    fakes = _fake_router(app, {ProviderKind.CODEX: []})

    async def check():
        with app.state.sessionmaker() as db:
            assert ai.get_config(db, uuid.UUID(user["id"]), ProviderKind.CODEX) is not None
        return ProviderStatus.CONNECTED

    fakes[ProviderKind.CODEX].check_connection = check
    response = client.post(f"/api/ai/providers/codex/{action}")
    assert response.status_code == 200
    assert response.json()["status"] == "connected"



def test_log_in_opens_the_cli_sign_in_when_signed_out(client, app, launched):
    register(client, "ada@example.com")
    fakes = _fake_router(app, {ProviderKind.CODEX: []})
    fakes[ProviderKind.CODEX].status = ProviderStatus.AUTH_REQUIRED
    result = client.post("/api/ai/providers/codex/connect").json()
    assert result["status"] == "login_started" and launched == [ProviderKind.CODEX]
    codex = next(p for p in client.get("/api/ai/providers").json() if p["kind"] == "codex")
    assert codex["config"]["enabled"] is False  # only switched on once signed in
    # After the user signs in, the page calls connect again and the provider turns on.
    fakes[ProviderKind.CODEX].status = ProviderStatus.CONNECTED
    assert client.post("/api/ai/providers/codex/connect").json()["status"] == "connected"
    assert launched == [ProviderKind.CODEX]


def test_log_in_reports_a_missing_cli_and_rejects_api_providers(client, app, launched):
    register(client, "ada@example.com")
    fakes = _fake_router(app, {ProviderKind.CLAUDE_CODE: []})

    async def missing():
        raise ProviderNotInstalledError("`claude` was not found on this computer.")

    fakes[ProviderKind.CLAUDE_CODE].check_connection = missing
    assert client.post("/api/ai/providers/claude_code/connect").json()["status"] == "not_installed"
    assert client.post("/api/ai/providers/openai_api/connect").status_code == 422
    assert launched == []


def test_log_in_is_refused_when_hosted(client, app, launched):
    register(client, "ada@example.com")
    app.state.settings.enable_local_providers = False
    try:
        assert client.post("/api/ai/providers/claude_code/connect").status_code == 409
    finally:
        app.state.settings.enable_local_providers = None
    assert launched == []


def test_daily_budget_caps_requests(client, app, launched):
    user = register(client, "ada@example.com")
    _fake_router(app, {ProviderKind.CLAUDE_CODE: [OK, OK]})
    client.post("/api/ai/providers/claude_code/connect")
    app.state.settings.ai_daily_request_budget = 20
    settings = client.put(
        "/api/ai/settings",
        json={"allow_fallback": False, "allow_paid_fallback": False, "daily_budget_percent": 10},
    ).json()
    assert (settings["daily_request_cap"], settings["requests_today"]) == (2, 0)
    # The advanced form doesn't send the percentage: it must stay as it was.
    kept = client.put(
        "/api/ai/settings", json={"allow_fallback": True, "allow_paid_fallback": False}
    )
    assert kept.json()["daily_budget_percent"] == 10

    assert client.post("/api/ai/test-run").status_code == 200
    with app.state.sessionmaker() as db:  # a second request made elsewhere today
        db.add(
            AIUsageEvent(
                user_id=user["id"],
                provider="claude_code",
                task="t",
                billing_mode="subscription",
                status="ok",
            )
        )
        db.commit()
    blocked = client.post("/api/ai/test-run")
    assert blocked.status_code == 503
    assert blocked.json()["detail"]["attempts"] == [
        {"provider": "claude_code", "outcome": "daily_budget"}
    ]
    assert client.get("/api/ai/settings").json()["requests_today"] == 2


def test_budget_percentage_is_validated(client):
    register(client, "ada@example.com")
    body = {"allow_fallback": False, "allow_paid_fallback": False}
    for bad in (0, 5, 101):
        res = client.put("/api/ai/settings", json={**body, "daily_budget_percent": bad})
        assert res.status_code == 422
