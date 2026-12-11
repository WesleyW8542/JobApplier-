"""Synthetic portal and mailbox served in memory by Playwright request routing."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Lock

from app.models.base import utcnow
from app.security.passwords import hash_password, verify_password
from app.services.email.base import EmailMessageSummary, EmailProvider, EmailSearch

DOMAIN = "practice-portal.invalid"
ORIGIN = f"https://{DOMAIN}"
SENDER = f"verification@{DOMAIN}"
SESSION_COOKIE = "practice_session"
SESSION_TTL = timedelta(minutes=20)
VERIFICATION_TTL = timedelta(minutes=5)


def practice_email(user_id: uuid.UUID) -> str:
    return f"candidate-{user_id.hex}@example.invalid"


class PracticeMailbox(EmailProvider):
    name = "practice"
    messages: dict[str, tuple[EmailMessageSummary, str]]

    def __init__(self) -> None:
        self.messages = {}

    async def search(self, query: EmailSearch) -> list[EmailMessageSummary]:
        return [
            message
            for message, _ in self.messages.values()
            if message.sender_domain in query.sender_domains
            and message.received_at >= query.received_after
            and (query.subject_contains is None or query.subject_contains in message.subject)
        ][: query.max_results]

    async def get_body_text(self, provider_message_id: str) -> str:
        return self.messages[provider_message_id][1]

    async def revoke(self) -> None:
        self.messages.clear()

    def deliver(self, recipient: str, body: str) -> None:
        message_id = uuid.uuid4().hex
        message = EmailMessageSummary(
            provider_message_id=message_id,
            sender=SENDER,
            sender_domain=DOMAIN,
            recipient=recipient,
            subject="Verify your practice email",
            received_at=utcnow(),
        )
        self.messages[message_id] = (message, body)


@dataclass
class PracticePortal:
    user_id: uuid.UUID
    mailbox: PracticeMailbox = field(default_factory=PracticeMailbox)
    password_hash: str | None = field(default=None, repr=False)
    started_at: datetime | None = None
    verification_expires: datetime | None = None
    verification_digest: bytes | None = field(default=None, repr=False)
    verified: bool = False
    session: str | None = field(default=None, repr=False)
    session_expires: datetime | None = None
    challenge: str | None = None
    failed_login_until: datetime | None = None

    @property
    def username(self) -> str:
        return practice_email(self.user_id)

    def landing(self, cookie: str) -> str:
        if self.challenge is not None:
            return self.challenge
        if (
            self.session
            and self.session_expires is not None
            and self.session_expires > utcnow()
            and secrets.compare_digest(self.session, cookie)
        ):
            return "signed_in"
        return "login" if self.password_hash else "register"

    def sign_in(self) -> str:
        self.session = secrets.token_urlsafe(32)
        self.session_expires = utcnow() + SESSION_TTL
        return "signed_in"

    def register(self, username: str, password: str) -> str:
        if self.password_hash:
            return "login"
        if username != self.username or len(password) < 12:
            return "needs_attention"
        self.started_at = utcnow()
        self.verification_expires = self.started_at + VERIFICATION_TTL
        self.password_hash = hash_password(password)
        code = f"{secrets.randbelow(1_000_000):06d}"
        self.verification_digest = hashlib.sha256(code.encode()).digest()
        self.mailbox.deliver(username, f"Practice verification code: {code}")
        return "verify"

    def login(self, username: str, password: str) -> str:
        if self.failed_login_until and self.failed_login_until > utcnow():
            return "rate_limited"
        if username != self.username or not verify_password(self.password_hash, password):
            self.failed_login_until = utcnow() + timedelta(seconds=30)
            return "needs_attention"
        return self.sign_in() if self.verified else "verify"

    def verify(self, code: str) -> str:
        if (
            self.verification_digest is None
            or self.verification_expires is None
            or self.verification_expires <= utcnow()
            or not secrets.compare_digest(
                self.verification_digest, hashlib.sha256(code.encode()).digest()
            )
        ):
            return "awaiting_verification"
        self.verified = True
        self.verification_digest = None
        self.mailbox.messages.clear()
        return self.sign_in()


class PracticePortals:
    def __init__(self) -> None:
        self._portals: dict[uuid.UUID, PracticePortal] = {}
        self._lock = Lock()

    def for_user(self, user_id: uuid.UUID) -> PracticePortal:
        with self._lock:
            if user_id not in self._portals:
                self._portals[user_id] = PracticePortal(user_id)
            return self._portals[user_id]
