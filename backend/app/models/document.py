from typing import Any

from sqlalchemy import BigInteger, Boolean, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class Document(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    """An uploaded file plus its parsed text and extraction suggestions."""

    __tablename__ = "documents"
    # The same file can't be uploaded twice by the same user.
    __table_args__ = (UniqueConstraint("user_id", "sha256"),)

    kind: Mapped[str] = mapped_column(String(20))  # resume | transcript | cover_letter | other
    label: Mapped[str | None] = mapped_column(String(200))  # e.g. "SWE resume v2"
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)  # default per kind
    filename: Mapped[str] = mapped_column(String(255))  # sanitized display name only
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(300))

    parse_status: Mapped[str] = mapped_column(String(20))  # parsed | failed
    parse_error: Mapped[str | None] = mapped_column(String(300))
    text_content: Mapped[str | None] = mapped_column(Text)
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extraction_status: Mapped[str] = mapped_column(String(20))  # none | pending_review | reviewed
