import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, String, Text, UniqueConstraint
from app.core.database import Base


class OAuthToken(Base):
    """Encrypted OAuth 2.0 credential storage for external integrations (e.g. Box)."""

    __tablename__ = "oauth_tokens"
    __table_args__ = (
        UniqueConstraint("provider", "account_label", name="uq_oauth_provider_account"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    provider = Column(String(50), nullable=False, index=True)
    account_label = Column(String(120), nullable=False, default="default")
    access_token_encrypted = Column(Text, nullable=False)
    refresh_token_encrypted = Column(Text, nullable=False)
    token_type = Column(String(32), nullable=False, default="bearer")
    scope = Column(String(255), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    external_user_id = Column(String(120), nullable=True)
    external_user_email = Column(String(255), nullable=True)
    external_user_name = Column(String(255), nullable=True)
    connected_by_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    last_refreshed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
