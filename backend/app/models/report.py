"""Daily reports and urgent alerts: per-user delivery settings and the report outbox."""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class NotificationSettings(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "notification_settings"
    __table_args__ = (UniqueConstraint("user_id"),)

    daily_report: Mapped[bool] = mapped_column(Boolean, default=False)
    report_interval_hours: Mapped[int | None] = mapped_column(Integer)
    report_hour: Mapped[int] = mapped_column(Integer, default=8)  # local hour, 0-23
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")  # IANA name
    email_delivery: Mapped[bool] = mapped_column(Boolean, default=False)  # needs SMTP
    urgent_alerts: Mapped[bool] = mapped_column(Boolean, default=True)
    next_report_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_alert_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    """A generated report. Built from counts and job titles only, never secrets (D29)."""

    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("report_key"),
        Index("ix_reports_user_created", "user_id", "created_at"),
    )

    kind: Mapped[str] = mapped_column(String(10))  # daily | summary | urgent
    report_key: Mapped[str] = mapped_column(String(200))
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    subject: Mapped[str] = mapped_column(String(200))
    body_text: Mapped[str] = mapped_column(Text)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # outbox (kept in the app) | sent | failed
    delivery: Mapped[str] = mapped_column(String(10), default="outbox")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_error: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
