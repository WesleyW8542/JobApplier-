import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class PortalSession(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "portal_sessions"
    __table_args__ = (UniqueConstraint("user_id", "domain"),)

    domain: Mapped[str] = mapped_column(String(253))
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("career_accounts.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(32))
    state_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
