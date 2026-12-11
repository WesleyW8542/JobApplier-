"""What each provider is, and how to build one from a user's saved settings."""

from dataclasses import dataclass

from app.core.config import Settings
from app.services.ai.base import AIProvider, BillingMode, ProviderKind


@dataclass(frozen=True)
class ProviderInfo:
    kind: ProviderKind
    label: str
    billing_mode: BillingMode
    needs_api_key: bool
    local_only: bool  # uses software/logins on this machine; never offered when hosted
    default_model: str | None
    model_hint: str
    description: str
    setup: str


CATALOG: dict[ProviderKind, ProviderInfo] = {
    info.kind: info
    for info in [
        ProviderInfo(
            ProviderKind.CLAUDE_CODE,
            "Claude Code",
            BillingMode.SUBSCRIPTION,
            False,
            True,
            None,
            "Optional, e.g. sonnet or opus. Blank uses your Claude Code default.",
            "Your own Claude Code CLI, signed in with your Claude plan. Uses your plan's limits.",
            "Install Claude Code and run `claude` once to sign in. Nothing else to configure.",
        ),
        ProviderInfo(
            ProviderKind.CODEX,
            "Codex",
            BillingMode.SUBSCRIPTION,
            False,
            True,
            None,
            "Optional. Blank uses your Codex default.",
            "Your own Codex CLI, signed in with your ChatGPT plan. Uses your plan's limits.",
            "Install the Codex CLI and run `codex login`.",
        ),
        ProviderInfo(
            ProviderKind.ANTHROPIC_API,
            "Anthropic API",
            BillingMode.API_KEY,
            True,
            False,
            "claude-opus-5-5",
            "Defaults to claude-opus-5-5.",
            "Claude models with your own Anthropic API key. Pay per use.",
            "Create an API key in the Claude Console (platform.claude.com) and paste it here.",
        ),
        ProviderInfo(
            ProviderKind.OPENAI_API,
            "OpenAI API",
            BillingMode.API_KEY,
            True,
            False,
            None,
            "Required. Pick one from the list after checking the connection.",
            "OpenAI models with your own API key. Pay per use.",
            "Create an API key at platform.openai.com and paste it here.",
        ),
        ProviderInfo(
            ProviderKind.GEMINI_API,
            "Gemini API",
            BillingMode.API_KEY,
            True,
            False,
            None,
            "Required. Pick one from the list after checking the connection.",
            "Google Gemini models with your own API key. Free tier or pay per use.",
            "Create an API key in Google AI Studio and paste it here.",
        ),
        ProviderInfo(
            ProviderKind.LOCAL,
            "Local model (Ollama)",
            BillingMode.LOCAL,
            False,
            True,
            None,
            "Required, e.g. a model you pulled with `ollama pull`.",
            "Open models running on this computer through Ollama. Free and private.",
            "Install Ollama, pull a model, and keep Ollama running.",
        ),
    ]
}


def is_available(info: ProviderInfo, settings: Settings) -> bool:
    return settings.local_providers_enabled or not info.local_only


def build_provider(
    kind: ProviderKind, *, model: str | None, api_key: str | None, settings: Settings
) -> AIProvider:
    """Imports are local so an unused provider's SDK never loads."""
    if kind is ProviderKind.ANTHROPIC_API:
        from app.services.ai.providers.anthropic_api import AnthropicAPIProvider

        return AnthropicAPIProvider(api_key or "", model)
    if kind is ProviderKind.OPENAI_API:
        from app.services.ai.providers.openai_api import OpenAIAPIProvider

        return OpenAIAPIProvider(api_key or "", model)
    if kind is ProviderKind.GEMINI_API:
        from app.services.ai.providers.gemini_api import GeminiAPIProvider

        return GeminiAPIProvider(api_key or "", model)
    if kind is ProviderKind.CLAUDE_CODE:
        from app.services.ai.providers.claude_code import ClaudeCodeProvider

        return ClaudeCodeProvider(model, executable=settings.claude_code_path)
    if kind is ProviderKind.CODEX:
        from app.services.ai.providers.codex_cli import CodexCLIProvider

        return CodexCLIProvider(model, executable=settings.codex_path)
    if kind is ProviderKind.LOCAL:
        from app.services.ai.providers.ollama import OllamaProvider

        return OllamaProvider(settings.ollama_url, model)
    raise ValueError(f"Unknown provider {kind}")
