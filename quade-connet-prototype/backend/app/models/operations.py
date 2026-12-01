import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WorkOrder(Base):
    """Project work order package (Master Spec Section 11: work_orders)."""

    __tablename__ = "work_orders"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(String(36), nullable=True, index=True)
    wo_number = Column(String(50), unique=True, nullable=False, index=True)
    code = Column(String(50), nullable=True, index=True)
    title = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    scope = Column(Text, nullable=False)
    status = Column(String(50), nullable=False, default="Draft", index=True)
    stage = Column(String(50), nullable=False, default="Draft", index=True)
    due_date = Column(Date, nullable=True)
    owner_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    estimated_hours = Column(Float, nullable=False, default=0.0)
    budget_hours = Column(Float, nullable=False, default=0.0)
    actual_hours = Column(Float, nullable=False, default=0.0)
    sheet_id = Column(String(80), nullable=True, index=True)
    assigned_engineer_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    target_date = Column(Date, nullable=True)
    assigned_to = Column(String(36), ForeignKey("users.id"), nullable=True)
    assigned_lead = Column(String(120), nullable=True)
    drawing_ref = Column(String(120), nullable=True)
    # Role-Specific Dashboards & Manual Work Order Creation fields
    room_name = Column(String(255), nullable=True)
    elevation_count = Column(Integer, nullable=False, default=1)
    level = Column(String(80), nullable=True)
    work_type = Column(String(80), nullable=True)
    product_type = Column(String(120), nullable=True)
    engineer_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    qc_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    estimated_engineer_hours = Column(Float, nullable=False, default=0.0)
    estimated_qc_hours = Column(Float, nullable=False, default=0.0)
    qc_notes = Column(Text, nullable=True)
    drawing_document_id = Column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    drawing_file_name = Column(String(255), nullable=True)
    drawing_mime_type = Column(String(120), nullable=True)
    drawing_size_bytes = Column(Integer, nullable=True)
    drawing_storage_path = Column(String(500), nullable=True)
    drawing_uploaded_at = Column(DateTime, nullable=True)
    # Millwork Engineering Work Breakdown Structure (WBS) Master Fields
    rfi_ref = Column(String(120), nullable=True)
    arch_plan_ref = Column(String(120), nullable=True)
    arch_elevation_ref = Column(String(120), nullable=True)
    mod_number = Column(String(80), nullable=True)
    room_number = Column(String(80), nullable=True)
    quantity = Column(Integer, nullable=False, default=1)
    is_mockup = Column(Boolean, nullable=False, default=False)
    remarks = Column(Text, nullable=True)
    similar_elevation_ref = Column(String(120), nullable=True)
    assigned_2d_engineer_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    assigned_qc_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    eng_planned_date = Column(Date, nullable=True)
    qc_planned_date = Column(Date, nullable=True)
    eng_estimated_hours = Column(Float, nullable=False, default=0.0)
    qc_estimated_hours = Column(Float, nullable=False, default=0.0)
    eng_actual_hours = Column(Float, nullable=False, default=0.0)
    qc_actual_hours = Column(Float, nullable=False, default=0.0)
    priority = Column(String(40), nullable=False, default="MEDIUM")
    eng_status = Column(String(50), nullable=False, default="Pending", index=True)
    qc_status = Column(String(50), nullable=False, default="Pending", index=True)
    estimation_snapshot = Column(Text, nullable=True)  # JSON snapshot of calculation inputs & rule version
    updated_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class Drawing(Base):
    """Shop drawing tracked under a project and optional work order (Master Spec Section 11: drawings)."""

    __tablename__ = "drawings"
    __table_args__ = (
        UniqueConstraint("project_id", "drawing_number", name="uq_project_drawing_number"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    work_order_id = Column(String(36), ForeignKey("work_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    drawing_number = Column(String(80), nullable=False)
    title = Column(String(255), nullable=False)
    version_set = Column(String(120), nullable=False, default="REV 00")
    tags = Column(String(255), nullable=True)
    elevation_title = Column(String(255), nullable=True)
    modules_desc = Column(Text, nullable=True)
    status = Column(String(40), nullable=False, default="DRAFT", index=True)
    current_revision = Column(String(30), nullable=False, default="REV00")
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class DrawingRevision(Base):
    """Immutable revision log for shop drawings (Master Spec Section 11: drawing_revisions)."""

    __tablename__ = "drawing_revisions"

    id = Column(String(36), primary_key=True, default=_uuid)
    drawing_id = Column(String(36), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False, index=True)
    revision_code = Column(String(30), nullable=False)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    status = Column(String(40), nullable=False, default="DRAFT")
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class RateHistory(Base):
    """Restricted labor trade rate schedule (Master Spec Section 11: rate_history)."""

    __tablename__ = "rate_history"

    id = Column(String(36), primary_key=True, default=_uuid)
    role_name = Column(String(120), nullable=False, index=True)
    hourly_rate = Column(Float, nullable=False)
    budget_hours = Column(Float, nullable=False, default=0.0)
    currency = Column(String(10), nullable=False, default="USD")
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class TimeLog(Base):
    """Logged hours with point-in-time rate snapshot and active timer tracking (time_logs)."""

    __tablename__ = "time_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    organization_id = Column(String(36), nullable=True, index=True)
    work_order_id = Column(String(36), ForeignKey("work_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    breakdown_id = Column(String(36), ForeignKey("work_order_breakdowns.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    hours = Column(Float, nullable=False, default=0.0)
    hourly_rate_snapshot = Column(Float, nullable=True)
    work_date = Column(Date, nullable=False, default=lambda: datetime.now(timezone.utc).date())
    notes = Column(Text, nullable=True)
    start_time = Column(DateTime, nullable=True)
    end_time = Column(DateTime, nullable=True)
    duration_minutes = Column(Float, nullable=True)
    started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    is_running = Column(Boolean, nullable=False, default=False, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class ProjectDocument(Base):
    """Unified Project Workspace S3 documents (input/ vs project_files/{sheet_id}/)."""

    __tablename__ = "project_documents"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    folder_type = Column(String(40), nullable=False, index=True)  # 'input' or 'project_files'
    sheet_id = Column(String(80), nullable=True, index=True)
    file_name = Column(String(255), nullable=False)
    s3_key = Column(String(500), nullable=False)
    uploaded_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class ProjectNote(Base):
    """Universal project-level notes readable and editable by all project roles."""

    __tablename__ = "project_notes"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    content = Column(Text, nullable=False, default="")
    updated_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class WorkOrderDocument(Base):
    """S3 drafting documents attached to a work order (work_order_documents)."""

    __tablename__ = "work_order_documents"

    id = Column(String(36), primary_key=True, default=_uuid)
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_name = Column(String(255), nullable=False)
    s3_key = Column(String(500), nullable=False)
    file_size = Column(Integer, nullable=False, default=0)
    mime_type = Column(String(120), nullable=False, default="application/pdf")
    uploaded_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class WorkOrderBreakdown(Base):
    """Hierarchical Millwork Engineering & QC WBS Micro-Tasks (work_order_breakdowns)."""

    __tablename__ = "work_order_breakdowns"

    id = Column(String(36), primary_key=True, default=_uuid)
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category = Column(String(40), nullable=False, default="engineering", index=True)  # 'engineering' | 'qc'
    task_name = Column(String(160), nullable=False)
    assigned_engineer_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    assigned_qc_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    estimated_hours = Column(Float, nullable=False, default=0.0)
    actual_hours = Column(Float, nullable=False, default=0.0)
    planned_date = Column(Date, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    status = Column(String(50), nullable=False, default="Pending", index=True)
    comments = Column(Text, nullable=True)
    sequence_order = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class QCChecklistCategory(Base):
    __tablename__ = "qc_checklist_categories"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(120), unique=True, nullable=False)
    display_order = Column(Integer, default=1, nullable=False)

    items = relationship(
        "QCChecklistItem",
        back_populates="category",
        cascade="all, delete-orphan",
        order_by="QCChecklistItem.display_order",
    )


class QCChecklistItem(Base):
    __tablename__ = "qc_checklist_items"

    id = Column(String(36), primary_key=True, default=_uuid)
    category_id = Column(
        String(36),
        ForeignKey("qc_checklist_categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_text = Column(Text, nullable=False)
    display_order = Column(Integer, default=1, nullable=False)

    category = relationship("QCChecklistCategory", back_populates="items")


class QCReviewResponse(Base):
    __tablename__ = "qc_review_responses"

    id = Column(String(36), primary_key=True, default=_uuid)
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    checklist_item_id = Column(
        String(36),
        ForeignKey("qc_checklist_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = Column(String(20), nullable=False)  # 'Pass', 'Fail', 'N/A'
    notes = Column(Text, nullable=True)
    reviewed_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class ProjectFolder(Base):
    __tablename__ = "project_folders"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(120), nullable=False)
    parent_id = Column(
        String(36),
        ForeignKey("project_folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    s3_prefix = Column(String(512), nullable=False)
    is_deleted = Column(Boolean, nullable=False, default=False)
    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class InternalQCResult(Base):
    __tablename__ = "internal_qc_results"
    __table_args__ = (
        UniqueConstraint("work_order_id", "item_key", name="uq_internal_qc_wo_item"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_key = Column(String(60), nullable=False)
    item_label = Column(String(160), nullable=False)
    status = Column(String(20), nullable=False, default="Pending")  # Pending, Pass, Fail, N/A
    comment = Column(Text, nullable=True)
    evidence = Column(String(255), nullable=True)
    checked_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)
