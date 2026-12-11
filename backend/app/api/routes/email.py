from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from app.api.deps import AuthDep, DbDep, RecentAuthDep
from app.services.credentials.vault import VaultUnavailable
from app.services.email import connections, oauth
from app.services.email.schemas import ConnectionOut, DisconnectOut, ProviderOut, StartOut

router = APIRouter(prefix="/email")


def _client(request: Request) -> httpx.Client:
    return httpx.Client(
        transport=getattr(request.app.state, "email_transport", None),
        timeout=8.0,
        follow_redirects=False,
    )


@router.get("")
def list_providers(request: Request, ctx: AuthDep, db: DbDep) -> list[ProviderOut]:
    return connections.list_connections(db, request.app.state.vault, ctx.user.id)


@router.post("/{provider}/start")
def start(
    provider: oauth.Provider,
    request: Request,
    ctx: RecentAuthDep,
    db: DbDep,
) -> StartOut:
    try:
        url = connections.start(db, request.app.state.vault, ctx.user.id, ctx.session.id, provider)
    except (VaultUnavailable, oauth.OAuthError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return StartOut(authorization_url=url)


@router.get("/{provider}/callback", include_in_schema=False)
def callback(
    provider: oauth.Provider,
    request: Request,
    ctx: AuthDep,
    db: DbDep,
    state: Annotated[str, Query(max_length=128)] = "",
    code: Annotated[str | None, Query(max_length=4096)] = None,
    error: Annotated[str | None, Query(max_length=128)] = None,
) -> RedirectResponse:
    with _client(request) as client:
        outcome = connections.complete(
            db,
            request.app.state.vault,
            client,
            ctx.user.id,
            ctx.session.id,
            provider,
            state,
            None if error else code,
        )
    return RedirectResponse(
        f"/email?connection={outcome}",
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/{provider}/check", response_model=ConnectionOut)
def check(provider: oauth.Provider, request: Request, ctx: AuthDep, db: DbDep):
    with _client(request) as client:
        try:
            return connections.check(db, request.app.state.vault, client, ctx.user.id, provider)
        except connections.ConnectionNotFound as exc:
            raise HTTPException(404, "Mailbox connection not found.") from exc
        except (VaultUnavailable, oauth.OAuthError) as exc:
            raise HTTPException(503, str(exc)) from exc


@router.delete("/{provider}")
def disconnect(
    provider: oauth.Provider,
    request: Request,
    ctx: RecentAuthDep,
    db: DbDep,
) -> DisconnectOut:
    with _client(request) as client:
        try:
            revoked = connections.disconnect(
                db, request.app.state.vault, client, ctx.user.id, provider
            )
        except connections.ConnectionNotFound as exc:
            raise HTTPException(404, "Mailbox connection not found.") from exc
    return DisconnectOut(provider=provider, revoked=revoked)
