import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class EmailConnection(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "email_connections"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)

    provider: Mapped[str] = mapped_column(String(12))
    mailbox: Mapped[str] = mapped_column(String(320))
    subject_id: Mapped[str] = mapped_column(String(320))
    token_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    status: Mapped[str] = mapped_column(String(24), default="connected")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Recruitment tracking (M16) is opt-in per mailbox.
    tracking_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_error: Mapped[str | None] = mapped_column(String(300))


class EmailOAuthState(UserOwned, Base):
    __tablename__ = "email_oauth_states"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(12))
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    verifier_ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
