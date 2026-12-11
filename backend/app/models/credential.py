import uuid

from sqlalchemy import ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class VaultKey(UserOwned, Base):
    __tablename__ = "vault_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)


class CareerAccount(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "career_accounts"
    __table_args__ = (UniqueConstraint("user_id", "domain", "username_digest"),)

    domain: Mapped[str] = mapped_column(String(253))
    company: Mapped[str] = mapped_column(String(200))
    username_digest: Mapped[str] = mapped_column(String(64))
    credential_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    status: Mapped[str] = mapped_column(String(24), default="active")


class CredentialAudit(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "credential_audit"

    account_id: Mapped[uuid.UUID] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(24))
