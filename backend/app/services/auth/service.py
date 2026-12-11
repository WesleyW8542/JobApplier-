"""Registration, login, sessions and re-authentication for our own app accounts."""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.base import utcnow
from app.models.user import User, UserSession
from app.security.passwords import hash_password, needs_rehash, verify_password

logger = logging.getLogger(__name__)


class AuthError(Exception):
    """Base for auth failures. Messages are safe to show to the client."""


class EmailTakenError(AuthError):
    pass


class InvalidCredentialsError(AuthError):
    pass


class AccountLockedError(AuthError):
    def __init__(self, retry_after: datetime) -> None:
        super().__init__("Too many failed attempts. Try again later.")
        self.retry_after = retry_after


@dataclass(frozen=True)
class IssuedSession:
    token: str  # goes only into the cookie, never stored or logged
    session: UserSession


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def register(db: Session, email: str, password: str) -> User:
    user = User(email=normalize_email(email), password_hash=hash_password(password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise EmailTakenError("An account with this email already exists.") from exc
    logger.info("user registered user_id=%s", user.id)
    return user


def authenticate(db: Session, settings: Settings, email: str, password: str) -> User:
    """Verify credentials with lockout. Commits the failure counter itself."""
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    now = utcnow()

    if user is not None and user.locked_until is not None and user.locked_until > now:
        raise AccountLockedError(user.locked_until)

    # Always run argon2 verification, even for unknown emails (timing equalization).
    ok = verify_password(user.password_hash if user else None, password)
    if user is None or not ok:
        if user is not None:
            user.failed_login_count += 1
            if user.failed_login_count >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_login_count = 0
                logger.warning("account locked after failed logins user_id=%s", user.id)
            db.commit()
        raise InvalidCredentialsError("Invalid email or password.")

    user.failed_login_count = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


def create_session(db: Session, settings: Settings, user: User) -> IssuedSession:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session = UserSession(
        user_id=user.id,
        token_hash=_hash_token(token),
        created_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
        last_reauth_at=now,  # logging in counts as recent authentication
    )
    db.add(session)
    db.flush()
    return IssuedSession(token=token, session=session)


def resolve_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == _hash_token(token))
    ).first()
    if row is None:
        return None
    session, user = row
    if session.expires_at <= utcnow():
        db.delete(session)
        db.commit()
        return None
    return session, user


def revoke_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == _hash_token(token)))


def reauthenticate(db: Session, settings: Settings, session: UserSession, user: User,
                   password: str) -> None:
    if not verify_password(user.password_hash, password):
        raise InvalidCredentialsError("Incorrect password.")
    session.last_reauth_at = utcnow()


def has_recent_auth(settings: Settings, session: UserSession) -> bool:
    return utcnow() - session.last_reauth_at <= timedelta(minutes=settings.reauth_window_minutes)
