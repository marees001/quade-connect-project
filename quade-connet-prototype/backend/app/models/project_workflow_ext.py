import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, Column, String, Text, Date, DateTime, Integer, Float, ForeignKey, Index
)
from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectEstimation(Base):
    """
    Internal & Client-published Project Estimation.
    Supports Draft -> In Review -> Approved -> Published -> Revision Required.
    """
    __tablename__ = "project_estimations"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    material_cost = Column(Float, default=0.0, nullable=False)
    material_notes = Column(Text, nullable=True)
    total_quantity = Column(Float, default=0.0, nullable=False)
    quantity_summary = Column(Text, nullable=True)
    labour_hours = Column(Float, default=0.0, nullable=False)
    labour_cost = Column(Float, default=0.0, nullable=False)
    total_estimated_cost = Column(Float, default=0.0, nullable=False)
    estimated_duration_days = Column(Integer, default=30, nullable=False)
    internal_notes = Column(Text, nullable=True)
    client_notes = Column(Text, nullable=True)

    publish_status = Column(String(30), default="Draft", nullable=False, index=True)
    published_snapshot = Column(Text, nullable=True)
    updated_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    approved_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    published_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ProjectMilestone(Base):
    """Project Planning & Gantt Milestones."""
    __tablename__ = "project_milestones"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    phase = Column(String(80), default="Planning", nullable=False)
    assigned_to = Column(String(36), ForeignKey("users.id"), nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    progress = Column(Float, default=0.0, nullable=False)
    status = Column(String(40), default="Pending", nullable=False)

    publish_status = Column(String(30), default="Draft", nullable=False, index=True)
    is_client_visible = Column(Boolean, default=False, nullable=False)
    published_snapshot = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ProjectUpdate(Base):
    """Admin-published updates & announcements visible in the Client Portal."""
    __tablename__ = "project_updates"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    update_type = Column(String(40), default="Progress", nullable=False)
    author_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    publish_status = Column(String(30), default="Published", nullable=False)
    published_at = Column(DateTime, default=_now)
    created_at = Column(DateTime, default=_now)


class ProjectApprovalHistory(Base):
    """Audit trail of approvals, rejections, publish actions, and revision requests."""
    __tablename__ = "project_approval_history"
    __table_args__ = (
        Index("ix_approval_hist_proj_created", "project_id", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(36), nullable=True)
    action = Column(String(40), nullable=False)
    actor_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)
