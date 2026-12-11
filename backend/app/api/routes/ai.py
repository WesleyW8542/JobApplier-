from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import AuthDep, DbDep, RecentAuthDep, SettingsDep
from app.services.ai import login
from app.services.ai import service as ai
from app.services.ai.base import (
    AIRequest,
    ProviderError,
    ProviderKind,
    ProviderNotInstalledError,
    ProviderStatus,
)
from app.services.ai.registry import CATALOG, is_available
from app.services.ai.router import (
    STATUS_FOR_REASON,
    AIRouter,
    AIUnavailableError,
    NoProviderConfiguredError,
    reason_code,
)
from app.services.ai.schemas import (
    AISettingsIO,
    AISettingsOut,
    ApiKeyIn,
    CheckOut,
    OrderIn,
    ProviderConfigIn,
    ProviderConfigOut,
    ProviderOut,
    TestRunOut,
    UsageOut,
)

router = APIRouter(prefix="/ai")

SAMPLE_REQUEST = AIRequest(
    task="connection_test",
    instructions=(
        "This is a connectivity test for a job-application assistant. Set ok to true and "
        "write one short, friendly sentence wishing a job seeker luck."
    ),
    output_schema={
        "type": "object",
        "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}},
        "required": ["ok", "message"],
        "additionalProperties": False,
    },
    max_output_tokens=2000,
    timeout_seconds=120,
)


def _router(request: Request) -> AIRouter:
    return request.app.state.ai_router


def _kind(value: str) -> ProviderKind:
    try:
        return ProviderKind(value)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown provider.") from None


def _config_out(config) -> ProviderConfigOut:
    return ProviderConfigOut(
        enabled=config.enabled,
        priority=config.priority,
        model=config.model,
        has_api_key=config.api_key_ciphertext is not None,
        api_key_hint=config.api_key_hint,
        daily_request_limit=config.daily_request_limit,
        monthly_token_limit=config.monthly_token_limit,
        last_status=config.last_status,
        last_checked_at=config.last_checked_at,
    )


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(ctx: AuthDep, db: DbDep, settings: SettingsDep) -> list[ProviderOut]:
    configs = {c.provider: c for c in ai.list_configs(db, ctx.user.id)}
    out = []
    for info in CATALOG.values():
        config = configs.get(info.kind.value)
        out.append(
            ProviderOut(
                kind=info.kind,
                label=info.label,
                billing_mode=info.billing_mode,
                needs_api_key=info.needs_api_key,
                local_only=info.local_only,
                available=is_available(info, settings),
                default_model=info.default_model,
                model_hint=info.model_hint,
                description=info.description,
                setup=info.setup,
                config=_config_out(config) if config else None,
            )
        )
    # Configured providers first, in the user's order.
    return sorted(out, key=lambda p: (p.config is None, p.config.priority if p.config else 0))


@router.put("/providers/{kind}", response_model=ProviderConfigOut)
def update_provider(
    kind: str, body: ProviderConfigIn, ctx: AuthDep, db: DbDep, settings: SettingsDep
) -> ProviderConfigOut:
    try:
        config = ai.update_config(
            db,
            settings,
            ctx.user.id,
            _kind(kind),
            enabled=body.enabled,
            model=body.model,
            daily_request_limit=body.daily_request_limit,
            monthly_token_limit=body.monthly_token_limit,
        )
    except ai.AIConfigError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _config_out(config)


@router.put("/providers/{kind}/api-key", status_code=status.HTTP_204_NO_CONTENT)
def save_api_key(
    kind: str, body: ApiKeyIn, request: Request, ctx: RecentAuthDep, db: DbDep
) -> None:
    """Write-only. Needs a recent password confirmation. The key is never returned."""
    try:
        ai.set_api_key(db, request.app.state.secret_box, ctx.user.id, _kind(kind), body.api_key)
    except ai.AIConfigError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.delete("/providers/{kind}/api-key", status_code=status.HTTP_204_NO_CONTENT)
def delete_api_key(kind: str, ctx: AuthDep, db: DbDep) -> None:
    ai.clear_api_key(db, ctx.user.id, _kind(kind))


@router.put("/providers-order", status_code=status.HTTP_204_NO_CONTENT)
def reorder_providers(body: OrderIn, ctx: AuthDep, db: DbDep) -> None:
    try:
        ai.set_order(db, ctx.user.id, body.order)
    except ai.AIConfigError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.post("/providers/{kind}/check", response_model=CheckOut)
async def check_provider(
    kind: str, request: Request, ctx: AuthDep, db: DbDep, settings: SettingsDep
) -> CheckOut:
    """Readiness check that uses no tokens: list models (APIs) or sign-in status (CLIs)."""
    provider_kind = _kind(kind)
    info = CATALOG[provider_kind]
    if not is_available(info, settings):
        return CheckOut(
            status=ProviderStatus.UNSUPPORTED_AUTH.value,
            detail="Only available when the app runs on your own computer.",
        )
    config = ai.get_or_create_config(db, ctx.user.id, provider_kind)
    # Release any insert lock before awaiting the provider. Concurrent checks use this row.
    db.commit()
    if info.needs_api_key and config.api_key_ciphertext is None:
        return CheckOut(status=ProviderStatus.AUTH_REQUIRED.value, detail="Add an API key first.")
    provider = _router(request).make_provider(config)
    models: list[str] = []
    try:
        if hasattr(provider, "list_models"):
            models = await provider.list_models()
            result = ProviderStatus.CONNECTED
        else:
            result = await provider.check_connection()
    except ProviderError as exc:
        code = reason_code(exc)
        result = STATUS_FOR_REASON.get(code, ProviderStatus.CONNECTION_FAILED)
        ai.mark_checked(db, config, result.value)
        return CheckOut(status=result.value, detail=str(exc))
    ai.mark_checked(db, config, result.value)
    return CheckOut(status=result.value, detail=getattr(provider, "detail", None), models=models)


@router.post("/providers/{kind}/connect", response_model=CheckOut)
async def connect_provider(
    kind: str, request: Request, ctx: AuthDep, db: DbDep, settings: SettingsDep
) -> CheckOut:
    """ "Log in": use Claude Code or Codex if already signed in, else open its own sign-in.

    The CLI's sign-in page belongs to Anthropic or OpenAI; the app never sees credentials.
    The page polls /check afterwards and calls this again to switch the provider on.
    """
    provider_kind = _kind(kind)
    info = CATALOG[provider_kind]
    if not login.supports_login(provider_kind):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{info.label} connects with an API key."
        )
    if not is_available(info, settings):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Sign-in is only available when the app runs on your own computer.",
        )
    config = ai.get_or_create_config(db, ctx.user.id, provider_kind)
    db.commit()
    provider = _router(request).make_provider(config)
    try:
        result = await provider.check_connection()
    except ProviderNotInstalledError:
        return CheckOut(status=ProviderStatus.NOT_INSTALLED.value, detail=info.setup)
    except ProviderError as exc:
        result = STATUS_FOR_REASON.get(reason_code(exc), ProviderStatus.CONNECTION_FAILED)
        ai.mark_checked(db, config, result.value)
        return CheckOut(status=result.value, detail=str(exc))
    if result is ProviderStatus.CONNECTED:
        config.enabled = True
        ai.mark_checked(db, config, result.value)
        return CheckOut(status=result.value, detail=getattr(provider, "detail", None))
    if result is not ProviderStatus.AUTH_REQUIRED:
        ai.mark_checked(db, config, result.value)
        return CheckOut(status=result.value, detail=getattr(provider, "detail", None))
    executable = (
        settings.claude_code_path
        if provider_kind is ProviderKind.CLAUDE_CODE
        else settings.codex_path
    )
    try:
        login.start_login(provider_kind, executable)
    except ProviderNotInstalledError:
        return CheckOut(status=ProviderStatus.NOT_INSTALLED.value, detail=info.setup)
    except OSError:
        return CheckOut(
            status=ProviderStatus.CONNECTION_FAILED.value,
            detail=f"Could not open the {info.label} sign-in. Try signing in from its CLI.",
        )
    return CheckOut(
        status="login_started",
        detail=f"Finish signing in to {info.label} in the window that opened.",
    )


@router.post("/test-run", response_model=TestRunOut)
async def test_run(request: Request, ctx: AuthDep, db: DbDep) -> TestRunOut:
    """One tiny real request through the router, using the user's provider order and rules."""
    try:
        routed = await _router(request).run(db, ctx.user.id, SAMPLE_REQUEST)
    except NoProviderConfiguredError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except AIUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "No provider completed the request.",
                "attempts": [
                    {"provider": a.provider.value, "outcome": a.outcome} for a in exc.attempts
                ],
            },
        ) from exc
    return TestRunOut(
        provider=routed.result.provider,
        model=routed.result.model,
        output=routed.result.output,
        latency_ms=round(routed.result.latency_ms, 1),
        attempts=[{"provider": a.provider.value, "outcome": a.outcome} for a in routed.attempts],
    )


def _settings_out(db, settings, user_id, prefs) -> AISettingsOut:
    return AISettingsOut(
        allow_fallback=prefs.allow_fallback,
        allow_paid_fallback=prefs.allow_paid_fallback,
        daily_budget_percent=prefs.daily_budget_percent,
        daily_request_cap=ai.daily_cap(settings, prefs),
        requests_today=ai.requests_today(db, user_id),
    )


@router.get("/settings", response_model=AISettingsOut)
def read_settings(ctx: AuthDep, db: DbDep, settings: SettingsDep) -> AISettingsOut:
    prefs = ai.get_settings(db, ctx.user.id)
    db.commit()
    return _settings_out(db, settings, ctx.user.id, prefs)


@router.put("/settings", response_model=AISettingsOut)
def write_settings(
    body: AISettingsIO, ctx: AuthDep, db: DbDep, settings: SettingsDep
) -> AISettingsOut:
    prefs = ai.update_settings(
        db,
        ctx.user.id,
        allow_fallback=body.allow_fallback,
        allow_paid_fallback=body.allow_paid_fallback,
        daily_budget_percent=body.daily_budget_percent,
    )
    return _settings_out(db, settings, ctx.user.id, prefs)


@router.get("/usage", response_model=UsageOut)
def read_usage(ctx: AuthDep, db: DbDep) -> UsageOut:
    return UsageOut.model_validate(ai.usage_summary(db, ctx.user.id), from_attributes=True)
