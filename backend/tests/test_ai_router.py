"""Router rules: ordering, fallback consent, paid-fallback consent, retries, limits."""

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.models.ai import AIUsageEvent, ProviderSwitchEvent
from app.services.ai import service as ai
from app.services.ai.base import (
    AIRequest,
    BillingMode,
    ProviderAuthError,
    ProviderKind,
    ProviderOutputError,
    ProviderRateLimitedError,
    ProviderRefusedError,
    ProviderTimeoutError,
)
from app.services.ai.providers.fake import FakeProvider
from app.services.ai.registry import CATALOG
from app.services.ai.router import AIRouter, AIUnavailableError, NoProviderConfiguredError
from tests.conftest import register

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
          "additionalProperties": False}
REQUEST = AIRequest(task="unit", instructions="Return ok.", untrusted_context="SECRET-JOB-TEXT",
                    output_schema=SCHEMA)
CC, CODEX, ANTH, LOCAL = (ProviderKind.CLAUDE_CODE, ProviderKind.CODEX,
                          ProviderKind.ANTHROPIC_API, ProviderKind.LOCAL)


class Env:
    """A user with providers configured directly through the service layer."""

    def __init__(self, app, client):
        self.app = app
        self.user_id = uuid.UUID(register(client, "ada@example.com")["id"])
        self.db = app.state.sessionmaker()
        self.fakes: dict[ProviderKind, FakeProvider] = {}
        self.router = AIRouter(app.state.settings, app.state.secret_box,
                               factory=lambda kind, config, key: self.fakes[kind])

    def provider(self, kind: ProviderKind, script: list, **limits) -> FakeProvider:
        if CATALOG[kind].needs_api_key:
            ai.set_api_key(self.db, self.app.state.secret_box, self.user_id, kind, "sk-test-key-1234")
        ai.update_config(self.db, self.app.state.settings, self.user_id, kind, enabled=True,
                         model=None, daily_request_limit=limits.get("daily"),
                         monthly_token_limit=limits.get("tokens"))
        fake = FakeProvider(kind, CATALOG[kind].billing_mode, script)
        self.fakes[kind] = fake
        return fake

    def order(self, *kinds):
        ai.set_order(self.db, self.user_id, list(kinds))

    def fallback(self, allow: bool, paid: bool = False):
        ai.update_settings(self.db, self.user_id, allow_fallback=allow, allow_paid_fallback=paid)

    def run(self):
        return asyncio.run(self.router.run(self.db, self.user_id, REQUEST))

    def switches(self):
        return list(self.db.scalars(select(ProviderSwitchEvent)))

    def events(self):
        return list(self.db.scalars(select(AIUsageEvent).order_by(AIUsageEvent.created_at)))


@pytest.fixture
def env(app, client):
    e = Env(app, client)
    yield e
    e.db.close()


def test_no_provider(env):
    with pytest.raises(NoProviderConfiguredError):
        env.run()


def test_primary_success_records_counts_only(env):
    env.provider(CC, [{"ok": True}])
    routed = env.run()
    assert routed.result.output == {"ok": True}
    [event] = env.events()
    assert (event.provider, event.status, event.input_tokens) == ("claude_code", "ok", 10)
    # Usage rows hold no prompt or output text.
    assert "SECRET-JOB-TEXT" not in repr({c: getattr(event, c) for c in event.__table__.columns.keys()})


def test_no_fallback_without_consent(env):
    env.provider(CC, [ProviderRateLimitedError("slow")])
    codex = env.provider(CODEX, [{"ok": True}])
    env.order(CC, CODEX)
    with pytest.raises(AIUnavailableError) as info:
        env.run()
    assert [a.outcome for a in info.value.attempts] == ["rate_limited"]
    assert codex.requests == []
    assert env.switches() == []


def test_fallback_between_subscriptions_is_recorded(env):
    env.provider(CC, [ProviderRateLimitedError("slow")])
    env.provider(CODEX, [{"ok": True}])
    env.order(CC, CODEX)
    env.fallback(True)
    routed = env.run()
    assert routed.result.provider is CODEX
    [switch] = env.switches()
    assert (switch.from_provider, switch.to_provider, switch.reason) == (
        "claude_code", "codex", "rate_limited")


def test_subscription_never_falls_back_to_paid_api_without_explicit_consent(env):
    env.provider(CC, [ProviderRateLimitedError("slow"), ProviderRateLimitedError("slow")])
    anth = env.provider(ANTH, [{"ok": True}])
    env.order(CC, ANTH)
    env.fallback(True, paid=False)
    with pytest.raises(AIUnavailableError) as info:
        env.run()
    assert [a.outcome for a in info.value.attempts] == ["rate_limited", "paid_fallback_not_allowed"]
    assert anth.requests == []

    env.fallback(True, paid=True)
    assert env.run().result.provider is ANTH
    assert env.switches()[0].to_provider == "anthropic_api"


def test_paid_skip_still_allows_free_local_fallback(env):
    env.provider(CC, [ProviderRateLimitedError("slow")])
    env.provider(ANTH, [{"ok": True}])
    env.provider(LOCAL, [{"ok": True}])
    env.order(CC, ANTH, LOCAL)
    env.fallback(True, paid=False)
    assert env.run().result.provider is LOCAL


def test_paid_flag_requires_fallback_flag(env):
    prefs = ai.update_settings(env.db, env.user_id, allow_fallback=False, allow_paid_fallback=True)
    assert prefs.allow_paid_fallback is False


def test_refusal_is_not_shopped_around(env):
    env.provider(CC, [ProviderRefusedError("no")])
    codex = env.provider(CODEX, [{"ok": True}])
    env.order(CC, CODEX)
    env.fallback(True)
    with pytest.raises(AIUnavailableError):
        env.run()
    assert codex.requests == []


def test_invalid_output_and_timeout_get_one_retry(env):
    fake = env.provider(CC, [{"ok": "not-a-bool"}, {"ok": True}])
    assert env.run().result.output == {"ok": True}
    assert len(fake.requests) == 2
    assert [e.status for e in env.events()] == ["invalid_output", "ok"]

    fake.script = [ProviderTimeoutError("t"), ProviderTimeoutError("t")]
    with pytest.raises(AIUnavailableError):
        env.run()


def test_schema_validation_catches_adapter_mistakes(env):
    env.provider(CC, [{"ok": True, "extra": 1}, ProviderOutputError("bad")])
    with pytest.raises(AIUnavailableError) as info:
        env.run()
    assert info.value.attempts[0].outcome == "invalid_output"


def test_daily_limit_skips_provider(env):
    env.provider(CC, [{"ok": True}, {"ok": True}], daily=1)
    env.provider(CODEX, [{"ok": True}])
    env.order(CC, CODEX)
    env.fallback(True)
    assert env.run().result.provider is CC
    routed = env.run()
    assert routed.result.provider is CODEX
    assert routed.attempts[0].outcome == "daily_limit"


def test_monthly_token_limit(env):
    env.provider(CC, [{"ok": True}, {"ok": True}], tokens=1000)
    env.run()  # 15 tokens
    env.db.add(AIUsageEvent(user_id=env.user_id, provider="claude_code", task="x",
                            billing_mode=BillingMode.SUBSCRIPTION.value, status="ok",
                            input_tokens=990, output_tokens=0))
    env.db.commit()
    with pytest.raises(AIUnavailableError) as info:
        env.run()
    assert info.value.attempts[0].outcome == "monthly_token_limit"


def test_auth_failure_updates_status(env):
    env.provider(CC, [ProviderAuthError("signed out")])
    with pytest.raises(AIUnavailableError):
        env.run()
    assert ai.get_config(env.db, env.user_id, CC).last_status == "auth_required"


def test_local_providers_unused_when_disabled(env):
    """A hosted deployment turns local providers off: saved local configs are ignored."""
    env.provider(CC, [{"ok": True}])
    env.router.settings = env.app.state.settings.model_copy(update={"enable_local_providers": False})
    with pytest.raises(NoProviderConfiguredError):
        env.run()
