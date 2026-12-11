"""OAuth code exchanges against fixed Gmail and Microsoft endpoints."""

import base64
import hashlib
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import Environment, Settings

Provider = Literal["gmail", "outlook"]
_GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
_GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"


class OAuthError(Exception):
    """A provider or configuration error safe for the application to display."""


class ReconnectRequired(OAuthError):
    pass


@dataclass(frozen=True)
class ProviderConfig:
    client_id: str
    client_secret: str = field(repr=False)
    authorize_url: str
    token_url: str
    profile_url: str
    scopes: tuple[str, ...]
    redirect_uri: str


class Tokens(BaseModel):
    access_token: str = Field(min_length=1, max_length=16_384, repr=False)
    refresh_token: str | None = Field(default=None, max_length=16_384, repr=False)
    expires_in: int = Field(ge=1, le=86_400)
    token_type: str
    scope: str | None = None


def redirect_uri(settings: Settings, provider: Provider) -> str:
    base = settings.email_oauth_origin.rstrip("/")
    parsed = urlsplit(base)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
        or base not in settings.cors_origins
        or (
            parsed.scheme != "https"
            and (
                parsed.scheme != "http"
                or parsed.hostname not in {"localhost", "127.0.0.1"}
                or settings.environment is Environment.PRODUCTION
            )
        )
    ):
        raise OAuthError("Configure EMAIL_OAUTH_ORIGIN as an allowed frontend origin.")
    return f"{base}/api/email/{provider}/callback"


def configuration(settings: Settings, provider: Provider) -> ProviderConfig:
    callback = redirect_uri(settings, provider)
    if provider == "gmail":
        client_id, secret = settings.gmail_client_id, settings.gmail_client_secret
        authorize = "https://accounts.google.com/o/oauth2/v2/auth"
        exchange_url = "https://oauth2.googleapis.com/token"
        profile = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
        scopes = (_GMAIL_SCOPE,)
    else:
        client_id, secret = settings.outlook_client_id, settings.outlook_client_secret
        authorize = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
        exchange_url = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
        profile = "https://graph.microsoft.com/v1.0/me"
        scopes = ("Mail.Read", "User.Read", "offline_access")
    if not client_id or secret is None or not secret.get_secret_value():
        raise OAuthError("Configure this provider's OAuth client ID and secret first.")
    return ProviderConfig(
        client_id, secret.get_secret_value(), authorize, exchange_url, profile, scopes, callback
    )


def authorization_url(config: ProviderConfig, provider: Provider, state: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    params = {
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "scope": " ".join(config.scopes),
        "state": state,
        "code_challenge": challenge.decode("ascii"),
        "code_challenge_method": "S256",
    }
    if provider == "gmail":
        params.update(access_type="offline", prompt="consent")
    else:
        params.update(response_mode="query", prompt="select_account")
    return f"{config.authorize_url}?{urlencode(params)}"


def _json(response: httpx.Response, *, token: bool = False) -> dict:
    if response.status_code == 401:
        raise ReconnectRequired("The provider rejected this connection. Reconnect to continue.")
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not response.is_success or not isinstance(data, dict):
        if token and isinstance(data, dict) and data.get("error") == "invalid_grant":
            raise ReconnectRequired(
                "Provider consent expired or was revoked. Reconnect to continue."
            )
        raise OAuthError("The email provider could not complete the request.")
    return data


def _send(client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    try:
        return client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise OAuthError("Could not reach the email provider.") from exc


def _tokens(client: httpx.Client, config: ProviderConfig, data: dict[str, str]) -> Tokens:
    response = _send(
        client,
        "POST",
        config.token_url,
        data={
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            **data,
        },
    )
    try:
        tokens = Tokens.model_validate(_json(response, token=True))
    except ValidationError as exc:
        raise OAuthError("The email provider returned an invalid token response.") from exc
    if tokens.token_type.casefold() != "bearer":
        raise OAuthError("The email provider returned an unsupported token type.")
    return tokens


def _validate_scope(tokens: Tokens, config: ProviderConfig, *, required: bool) -> None:
    if tokens.scope is None and not required:
        return
    scope = {part.rsplit("/", 1)[-1].casefold() for part in (tokens.scope or "").split()}
    expected = {part.rsplit("/", 1)[-1].casefold() for part in config.scopes} - {"offline_access"}
    if not expected <= scope:
        raise ReconnectRequired("Grant the requested read permissions to connect this mailbox.")


def exchange(
    client: httpx.Client,
    config: ProviderConfig,
    code: str,
    verifier: str,
) -> Tokens:
    tokens = _tokens(
        client,
        config,
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": config.redirect_uri,
        },
    )
    _validate_scope(tokens, config, required=True)
    if not tokens.refresh_token:
        raise ReconnectRequired("The provider did not grant offline access. Reconnect to continue.")
    return tokens


def refresh(client: httpx.Client, config: ProviderConfig, token: str) -> Tokens:
    updated = _tokens(client, config, {"grant_type": "refresh_token", "refresh_token": token})
    _validate_scope(updated, config, required=False)
    return updated.model_copy(update={"refresh_token": updated.refresh_token or token})


def identity(
    client: httpx.Client,
    config: ProviderConfig,
    provider: Provider,
    token: str,
) -> tuple[str, str]:
    params = {"$select": "id,mail,userPrincipalName"} if provider == "outlook" else {}
    data = _json(
        _send(
            client,
            "GET",
            config.profile_url,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
        )
    )
    if provider == "gmail":
        mailbox = data.get("emailAddress")
        subject = mailbox
    else:
        mailbox = data.get("mail") or data.get("userPrincipalName")
        subject = data.get("id")
    if (
        not isinstance(mailbox, str)
        or "@" not in mailbox
        or len(mailbox) > 320
        or not isinstance(subject, str)
        or not subject
        or len(subject) > 320
    ):
        raise OAuthError("The provider did not identify a mailbox.")
    return subject, mailbox


def revoke_gmail(client: httpx.Client, token: str) -> bool:
    try:
        return _send(client, "POST", _GOOGLE_REVOKE, data={"token": token}).is_success
    except OAuthError:
        return False
