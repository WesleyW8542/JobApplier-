import base64
import hashlib
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.models.base import utcnow
from app.models.email import EmailConnection, EmailOAuthState
from tests.conftest import register

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class FakeOAuth:
    def __init__(self):
        self.requests = []
        self.access = "synthetic-mail-access"
        self.refresh = "synthetic-mail-refresh"
        self.verifier = None
        self.expired = False
        self.mailbox = "mailbox@example.com"
        self.grant_scope = True

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        params = parse_qs(request.content.decode())
        host = request.url.host
        if request.url.path.endswith("/token"):
            grant = params["grant_type"][0]
            expected = "gmail" if host == "oauth2.googleapis.com" else "outlook"
            assert params["client_id"] == [f"practice-{expected}"]
            assert params["client_secret"] == ["synthetic-oauth-client-value"]
            if grant == "authorization_code":
                assert params["code"] == ["synthetic-code"]
                assert params["redirect_uri"] == [
                    f"http://localhost:3000/api/email/{expected}/callback"
                ]
                self.verifier = params["code_verifier"][0]
            elif grant == "refresh_token":
                assert params["refresh_token"] == [self.refresh]
                if self.expired:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                if expected == "outlook":
                    self.refresh = "synthetic-mail-rotated"
            else:
                raise AssertionError("Unexpected OAuth grant")
            scope = GMAIL_SCOPE if expected == "gmail" else "Mail.Read User.Read"
            return httpx.Response(
                200,
                json={
                    "scope": scope if self.grant_scope else "profile",
                    "access_token": self.access,
                    "refresh_token": self.refresh,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                },
            )
        if request.url.path == "/revoke":
            assert host == "oauth2.googleapis.com"
            assert params == {"token": [self.refresh]}
            return httpx.Response(200)
        assert request.headers["authorization"] == f"Bearer {self.access}"
        if host == "gmail.googleapis.com":
            assert request.url.path == "/gmail/v1/users/me/profile"
            return httpx.Response(200, json={"emailAddress": self.mailbox})
        if host == "graph.microsoft.com":
            assert request.url.path == "/v1.0/me"
            return httpx.Response(200, json={"id": self.mailbox, "mail": self.mailbox})
        raise AssertionError("Unexpected provider call")


@pytest.fixture
def oauth_mock(app):
    fake = FakeOAuth()
    app.state.email_transport = httpx.MockTransport(fake.handle)
    settings = app.state.settings
    settings.gmail_client_id = "practice-gmail"
    settings.outlook_client_id = "practice-outlook"
    settings.gmail_client_secret = SecretStr("synthetic-oauth-client-value")
    settings.outlook_client_secret = SecretStr("synthetic-oauth-client-value")
    return fake


def begin(client, provider):
    response = client.post(f"/api/email/{provider}/start")
    assert response.status_code == 200, response.text
    return urlsplit(response.json()["authorization_url"])


def callback(client, provider, state, **overrides):
    return client.get(
        f"/api/email/{provider}/callback",
        params={"state": state, "code": "synthetic-code", **overrides},
        follow_redirects=False,
    )


@pytest.mark.parametrize(
    "provider, host",
    [
        ("gmail", "accounts.google.com"),
        ("outlook", "login.microsoftonline.com"),
    ],
)
def test_email_connect_check_refresh_disconnect(client, app, oauth_mock, provider, host):
    register(client, "ada@example.com")
    start = begin(client, provider)
    assert start.hostname == host
    params = parse_qs(start.query)
    assert params["code_challenge_method"] == ["S256"]
    state = params["state"][0]
    with app.state.sessionmaker() as db:
        row = db.scalar(select(EmailOAuthState))
        assert row.state_hash != state and state.encode() not in row.verifier_ciphertext

    response = callback(client, provider, state)
    assert (
        response.status_code == 303
        and response.headers["location"] == "/email?connection=connected"
    )
    assert response.headers["cache-control"] == "no-store"
    actual = base64.urlsafe_b64encode(hashlib.sha256(oauth_mock.verifier.encode()).digest()).rstrip(
        b"="
    )
    assert params["code_challenge"] == [actual.decode()]
    calls = len(oauth_mock.requests)
    replay = callback(client, provider, state)
    assert replay.headers["location"].endswith("invalid_state")
    assert len(oauth_mock.requests) == calls
    data = next(p for p in client.get("/api/email").json() if p["provider"] == provider)
    assert data["redirect_uri"] == params["redirect_uri"][0]
    assert data["connection"]["mailbox"] == oauth_mock.mailbox
    assert "access_token" not in data["connection"]

    with app.state.sessionmaker() as db:
        row = db.scalar(select(EmailConnection))
        assert oauth_mock.access.encode() not in row.token_ciphertext
        assert oauth_mock.refresh.encode() not in row.token_ciphertext
        db.execute(update(EmailConnection).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    assert client.post(f"/api/email/{provider}/check").json()["status"] == "connected"
    assert len(oauth_mock.requests) == calls + 2
    result = client.delete(f"/api/email/{provider}")
    assert result.json()["revoked"] is (provider == "gmail")
    assert client.post(f"/api/email/{provider}/check").status_code == 404


def test_mismatched_provider_expiry_scope_and_refresh_failure(client, app, oauth_mock):
    register(client, "ada@example.com")
    state = parse_qs(begin(client, "gmail").query)["state"][0]
    assert callback(client, "outlook", state).headers["location"].endswith("invalid_state")
    with app.state.sessionmaker() as db:
        db.execute(update(EmailOAuthState).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    assert callback(client, "gmail", state).headers["location"].endswith("invalid_state")
    assert not oauth_mock.requests

    state = parse_qs(begin(client, "gmail").query)["state"][0]
    assert (
        callback(client, "gmail", state, error="access_denied")
        .headers["location"]
        .endswith("cancelled")
    )
    assert not oauth_mock.requests
    oauth_mock.grant_scope = False
    state = parse_qs(begin(client, "gmail").query)["state"][0]
    assert callback(client, "gmail", state).headers["location"].endswith("connection_failed")
    assert client.get("/api/email").json()[0]["connection"] is None

    oauth_mock.grant_scope = True
    state = parse_qs(begin(client, "gmail").query)["state"][0]
    assert callback(client, "gmail", state).headers["location"].endswith("connected")
    with app.state.sessionmaker() as db:
        db.execute(update(EmailConnection).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    oauth_mock.expired = True
    assert client.post("/api/email/gmail/check").json()["status"] == "reconnect"


def test_email_requires_provider_configuration(client):
    register(client, "ada@example.com")
    providers = client.get("/api/email").json()
    assert all(not item["configured"] for item in providers)
    gmail = next(item for item in providers if item["provider"] == "gmail")
    assert gmail["redirect_uri"] == "http://localhost:3000/api/email/gmail/callback"
    assert client.post("/api/email/gmail/start").status_code == 409
