"""SQLAlchemy models for one-way Calendar Plugins (Google Calendar & Outlook)."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from app.core.database import Base


class CalendarConnection(Base):
    __tablename__ = "calendar_connections"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(20), nullable=False)  # "google" | "outlook"
    encrypted_access_token = Column(Text, nullable=False)
    encrypted_refresh_token = Column(Text, nullable=True)
    token_expires_at = Column(DateTime, nullable=True)
    scopes = Column(JSON, nullable=False, default=list)
    include_project_name = Column(Boolean, default=False, nullable=False)
    include_client_name = Column(Boolean, default=False, nullable=False)
    connected_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    last_sync_at = Column(DateTime, nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)
    token_expired = Column(Boolean, default=False, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_calendar_user_provider"),
    )


class CalendarEventLink(Base):
    __tablename__ = "calendar_event_links"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    connection_id = Column(
        String(36),
        ForeignKey("calendar_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_type = Column(String(30), nullable=False)  # "work_order" | "qc_review" | "milestone" | "task"
    entity_id = Column(String(36), nullable=False, index=True)
    external_event_id = Column(String(255), nullable=False)
    last_pushed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    checksum = Column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint("connection_id", "entity_type", "entity_id", name="uq_calendar_event_dedupe"),
    )


class CalendarOAuthState(Base):
    __tablename__ = "calendar_oauth_states"

    state = Column(String(128), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(20), nullable=False)
    expires_at = Column(DateTime, nullable=False)
