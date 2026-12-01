"""Stage 7 Task model (work order execution tasks assigned to engineers)."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, Date, DateTime, Float, ForeignKey, String, Text
from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Task(Base):
    __tablename__ = "tasks"

    id = Column(String(36), primary_key=True, default=_uuid)
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id = Column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="Todo", index=True)
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    due_date = Column(Date, nullable=True)
    estimated_hours = Column(Float, nullable=False, default=0.0)
    notes = Column(Text, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)
