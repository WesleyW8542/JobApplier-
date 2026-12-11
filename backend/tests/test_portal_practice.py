import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.models.base import utcnow
from app.models.portal import PortalSession
from app.services.authentication.practice_site import DOMAIN, SENDER, PracticeMailbox
from app.services.email.verification import registration_code
from tests.conftest import register


def run(client, authorize=False):
    response = client.post("/api/portal/practice", json={"authorize_registration": authorize})
    assert response.status_code == 200, response.text
    return response.json()


def expire(db_app):
    with db_app.state.sessionmaker() as db:
        db.execute(update(PortalSession).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()


def test_practice_registration_verification_reuse_and_login(client, app):
    user = register(client, "ada@example.com")
    site = app.state.practice_portals.for_user(uuid.UUID(user["id"]))
    assert client.get("/api/portal/practice").json()["status"] == "not_started"
    assert run(client)["status"] == "authorization_required"
    assert client.get("/api/credentials").json() == []
    assert site.password_hash is None
    response = client.post(
        "/api/portal/practice",
        json={
            "authorize_registration": True,
            "url": "https://example.com/",
        },
    )
    assert response.status_code == 422

    result = run(client, True)
    assert result["status"] == "signed_in"
    assert result["expires_at"] and result["account_id"]
    assert site.verified and not site.mailbox.messages and site.verification_digest is None
    access = client.get("/api/credentials").json()
    assert len(access) == 1
    assert access[0]["domain"] == DOMAIN and access[0]["status"] == "active"
    with app.state.sessionmaker() as db:
        row = db.scalar(select(PortalSession))
        assert site.session.encode() not in row.state_ciphertext

    token = site.session
    second = run(client)
    assert second["status"] == "reused"
    assert second["expires_at"] == result["expires_at"] and site.session == token
    expire(app)
    assert client.get("/api/portal/practice").json()["status"] == "expired"
    assert run(client)["status"] == "signed_in"
    assert site.session != token
    assert len(client.get("/api/credentials").json()) == 1

    account_id = access[0]["id"]
    assert (
        client.patch(
            f"/api/credentials/{account_id}", json={"password": "wrong-practice-password"}
        ).status_code
        == 200
    )
    expire(app)
    assert run(client)["status"] == "needs_attention"
    assert client.get("/api/credentials").json()[0]["status"] == "needs_attention"
    rejected_at = site.failed_login_until
    assert run(client)["status"] == "manual_account"
    assert site.failed_login_until == rejected_at
    assert client.delete(f"/api/credentials/{account_id}").status_code == 204
    assert client.get("/api/portal/practice").json()["status"] == "not_started"


@pytest.mark.parametrize("challenge", ["captcha", "mfa", "rate_limited"])
def test_practice_challenges_pause_before_credentials(client, app, challenge):
    user = register(client, "ada@example.com")
    site = app.state.practice_portals.for_user(uuid.UUID(user["id"]))
    site.challenge = challenge
    assert run(client, True)["status"] == challenge
    assert client.get("/api/credentials").json() == []
    assert site.password_hash is None
    assert not site.mailbox.messages


def test_verification_checks_sender_recipient_subject_and_time():
    recipient = "practice@example.invalid"
    mailbox = PracticeMailbox()
    started = utcnow() - timedelta(seconds=1)
    expires = utcnow() + timedelta(minutes=5)
    mailbox.deliver(recipient, "Practice verification code: 100000")
    _, (message, body) = next(iter(mailbox.messages.items()))
    for override in (
        {"sender": "other@practice-portal.invalid"},
        {"sender_domain": "lookalike-practice-portal.invalid"},
        {"recipient": "other@example.invalid"},
        {"subject": "Your login code"},
        {"received_at": started - timedelta(seconds=1)},
    ):
        mailbox.messages = {"wrong": (message.model_copy(update=override), body)}
        assert (
            asyncio.run(
                registration_code(
                    mailbox,
                    recipient=recipient,
                    sender=SENDER,
                    started_at=started,
                    expires_at=expires,
                )
            )
            is None
        )
    mailbox.messages = {message.provider_message_id: (message, body)}
    assert (
        asyncio.run(
            registration_code(
                mailbox,
                recipient=recipient,
                sender=SENDER,
                started_at=started,
                expires_at=expires,
            )
        )
        == "100000"
    )
    mailbox.deliver(recipient, "Practice verification code: 200000")
    assert (
        asyncio.run(
            registration_code(
                mailbox,
                recipient=recipient,
                sender=SENDER,
                started_at=started,
                expires_at=expires,
            )
        )
        is None
    )
