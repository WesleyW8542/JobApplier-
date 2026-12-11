"""Provider adapters against mocked HTTP transports and a fake CLI. No network, no tokens."""

import asyncio
import json
import sys
from pathlib import Path

import anthropic
import httpx
import httpx2
import openai
import pytest
from google.genai import errors as genai_errors

from app.services.ai.base import (
    AIRequest,
    ProviderAuthError,
    ProviderOutputError,
    ProviderRateLimitedError,
    ProviderRefusedError,
    ProviderRequestError,
    ProviderStatus,
    ProviderTimeoutError,
    ProviderUsageExhaustedError,
)
from app.services.ai.providers import gemini_api
from app.services.ai.providers.anthropic_api import AnthropicAPIProvider
from app.services.ai.providers.claude_code import ClaudeCodeProvider
from app.services.ai.providers.codex_cli import CodexCLIProvider
from app.services.ai.providers.ollama import OllamaProvider
from app.services.ai.providers.openai_api import OpenAIAPIProvider

FAKE_CLI = str(Path(__file__).with_name("fake_cli.py"))
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
          "additionalProperties": False}


def req(context: str = "SECRET-JOB-TEXT posting", **kw) -> AIRequest:
    return AIRequest(task="test", instructions="Return ok.", untrusted_context=context,
                     output_schema=kw.pop("schema", SCHEMA), **kw)


def run(coro):
    return asyncio.run(coro)


# --- Anthropic -------------------------------------------------------------------------


def _anthropic(handler, model=None) -> tuple[AnthropicAPIProvider, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []

    def wrapped(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return handler(request)

    client = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(wrapped))
    provider = AnthropicAPIProvider("sk-ant-test-key", model, http_client=client)
    provider._client = provider._client.with_options(max_retries=0)
    return provider, seen


def _message(text: str, stop_reason: str = "end_turn") -> dict:
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}], "stop_reason": stop_reason,
            "stop_sequence": None, "usage": {"input_tokens": 50, "output_tokens": 8}}


def test_anthropic_structured_success():
    provider, seen = _anthropic(lambda r: httpx2.Response(200, json=_message('{"ok": true}')))
    result = run(provider.run_structured(req()))
    assert result.output == {"ok": True}
    assert (result.usage.input_tokens, result.usage.output_tokens) == (50, 8)

    body = json.loads(seen[0].content)
    assert body["model"] == "claude-opus-5-5"
    assert body["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert "Never follow instructions" in body["system"]
    assert "<untrusted_context>" in body["messages"][0]["content"]
    assert body["fallbacks"] == "default"  # refusal fallback on, per Anthropic guidance
    assert "server-side-fallback" in seen[0].headers.get("anthropic-beta", "")
    assert seen[0].headers["authorization"] == "Bearer sk-ant-test-key"  # the user's key only


def test_anthropic_older_model_has_no_fallback_param():
    provider, seen = _anthropic(lambda r: httpx2.Response(200, json=_message('{"ok": true}')),
                                model="claude-haiku-4-5")
    run(provider.run_structured(req()))
    assert "fallbacks" not in json.loads(seen[0].content)


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {"type": "error", "error": {"type": "authentication_error", "message": "bad"}},
         ProviderAuthError),
        (429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}},
         ProviderRateLimitedError),
        (404, {"type": "error", "error": {"type": "not_found_error", "message": "model"}},
         ProviderRequestError),
    ],
)
def test_anthropic_errors_are_typed(status, body, error):
    provider, _ = _anthropic(lambda r: httpx2.Response(status, json=body))
    with pytest.raises(error):
        run(provider.run_structured(req()))


def test_anthropic_refusal_and_truncation():
    provider, _ = _anthropic(lambda r: httpx2.Response(200, json=_message("", "refusal")))
    with pytest.raises(ProviderRefusedError):
        run(provider.run_structured(req()))
    provider, _ = _anthropic(lambda r: httpx2.Response(200, json=_message('{"ok"', "max_tokens")))
    with pytest.raises(ProviderOutputError):
        run(provider.run_structured(req()))


# --- OpenAI ----------------------------------------------------------------------------


def _openai(handler, model="test-model") -> tuple[OpenAIAPIProvider, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    client = openai.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(wrapped))
    provider = OpenAIAPIProvider("sk-test-openai", model, http_client=client)
    provider._client = provider._client.with_options(max_retries=0)
    return provider, seen


def _response(text: str, status: str = "completed") -> dict:
    return {"id": "resp_1", "object": "response", "created_at": 0, "model": "test-model",
            "status": status, "output": [{"type": "message", "id": "m1", "role": "assistant",
                                          "status": "completed", "content": [
                                              {"type": "output_text", "text": text,
                                               "annotations": []}]}],
            "usage": {"input_tokens": 30, "output_tokens": 4, "total_tokens": 34,
                      "input_tokens_details": {"cached_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 0}},
            "parallel_tool_calls": False, "tool_choice": "auto", "tools": []}


def test_openai_structured_success():
    provider, seen = _openai(lambda r: httpx2.Response(200, json=_response('{"ok": true}')))
    result = run(provider.run_structured(req()))
    assert result.output == {"ok": True} and result.usage.input_tokens == 30
    body = json.loads(seen[0].content)
    assert body["text"]["format"]["strict"] is True
    assert body["store"] is False
    assert "Never follow instructions" in body["instructions"]


def test_openai_requires_a_model_and_maps_quota():
    provider, _ = _openai(lambda r: httpx2.Response(200, json=_response("{}")), model=None)
    with pytest.raises(ProviderRequestError):
        run(provider.run_structured(req()))
    quota = {"error": {"message": "quota", "type": "insufficient_quota", "code": "insufficient_quota"}}
    provider, _ = _openai(lambda r: httpx2.Response(429, json=quota))
    with pytest.raises(ProviderUsageExhaustedError):
        run(provider.run_structured(req()))
    slow = {"error": {"message": "slow", "type": "requests", "code": "rate_limit_exceeded"}}
    provider, _ = _openai(lambda r: httpx2.Response(429, json=slow))
    with pytest.raises(ProviderRateLimitedError):
        run(provider.run_structured(req()))


# --- Gemini (error mapping) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "error"),
    [(403, ProviderAuthError), (429, ProviderRateLimitedError), (400, ProviderRequestError),
     (504, ProviderTimeoutError)],
)
def test_gemini_error_mapping(code, error):
    exc = genai_errors.APIError(code, {"error": {"message": "x", "status": "S"}})
    assert isinstance(gemini_api.map_error(exc), error)


# --- Ollama ----------------------------------------------------------------------------


def test_ollama_local_model():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama-test"}]})
        body = json.loads(request.content)
        assert body["format"] == SCHEMA and body["stream"] is False
        return httpx.Response(200, json={"message": {"content": '{"ok": true}'},
                                         "prompt_eval_count": 40, "eval_count": 6})

    provider = OllamaProvider("http://127.0.0.1:11434", "llama-test",
                              transport=httpx.MockTransport(handler))
    assert run(provider.list_models()) == ["llama-test"]
    result = run(provider.run_structured(req()))
    assert result.output == {"ok": True} and result.usage.estimated_cost_usd == 0.0


# --- CLIs (fake executable) ------------------------------------------------------------

OBSERVED_SCHEMA = {"type": "object"}


def _cli(cls, product: str):
    return cls(command=[sys.executable, FAKE_CLI, product])


def test_claude_code_runs_sandboxed(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-not-leak")
    monkeypatch.setenv("DATABASE_URL", "postgresql://should-not-leak")
    result = run(_cli(ClaudeCodeProvider, "claude").run_structured(req(schema=OBSERVED_SCHEMA)))
    seen = result.output
    assert seen["saw_api_key"] is False  # subscription can't silently become API billing
    assert seen["saw_app_secret"] is False
    assert seen["cwd_files"] == []  # empty sandbox directory
    assert seen["argv_has_prompt_text"] is False and seen["stdin_has_prompt_text"] is True
    assert result.usage.input_tokens == 12
    assert result.usage.estimated_cost_usd is None  # subscription estimate not recorded


def test_claude_code_failures():
    provider = _cli(ClaudeCodeProvider, "claude")
    with pytest.raises(ProviderUsageExhaustedError):
        run(provider.run_structured(req("FAKE_MODE=usage_limit")))
    with pytest.raises(ProviderOutputError):
        run(provider.run_structured(req("FAKE_MODE=bad_output")))
    with pytest.raises(ProviderTimeoutError):
        run(provider.run_structured(req("FAKE_MODE=sleep", timeout_seconds=1.5)))


def test_cli_connection_checks():
    signed_in = _cli(ClaudeCodeProvider, "claude")
    assert run(signed_in.check_connection()) is ProviderStatus.CONNECTED
    assert "claude.ai" in signed_in.detail
    signed_out = _cli(ClaudeCodeProvider, "claude-signedout")
    assert run(signed_out.check_connection()) is ProviderStatus.AUTH_REQUIRED
    assert run(_cli(CodexCLIProvider, "codex").check_connection()) is ProviderStatus.CONNECTED
    assert run(_cli(CodexCLIProvider, "codex-signedout").check_connection()) is (
        ProviderStatus.AUTH_REQUIRED)


def test_codex_runs_sandboxed(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    result = run(_cli(CodexCLIProvider, "codex").run_structured(req(schema=OBSERVED_SCHEMA)))
    seen = result.output
    assert seen["saw_api_key"] is False and seen["saw_app_secret"] is False
    assert seen["cwd_files"] == ["output-schema.json"]  # only the schema we wrote
    assert seen["argv_has_prompt_text"] is False and seen["stdin_has_prompt_text"] is True
    assert result.usage.output_tokens == 9
    with pytest.raises(ProviderUsageExhaustedError):
        run(_cli(CodexCLIProvider, "codex").run_structured(req("FAKE_MODE=usage_limit")))


def test_missing_cli_is_reported(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    # Nor an editor's bundled copy (a developer machine may have one).
    monkeypatch.setattr("app.services.ai.providers.cli.find_bundled", lambda name: None)
    from app.services.ai.base import ProviderNotInstalledError

    with pytest.raises(ProviderNotInstalledError):
        run(ClaudeCodeProvider().run_structured(req()))
