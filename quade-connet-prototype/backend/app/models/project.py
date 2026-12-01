import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, Column, String, Text, Date, DateTime, Integer, Float, ForeignKey,
    Enum, UniqueConstraint, Index,
)
from app.core.database import Base
from app.models.audit_event import AuditEvent  # noqa: F401 - re-export canonical AuditEvent


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


_STATE_BY_REVIEW_STATUS = {
    "draft": "draft",
    "pending": "pending_review",
    "approved": "approved",
    "rejected": "rejected",
    "info_requested": "info_requested",
}


def _default_workflow_state(context) -> str:
    """Derive workflow_state from review_status at insert time (keeps seeds consistent)."""
    review_status = context.get_current_parameters().get("review_status")
    return _STATE_BY_REVIEW_STATUS.get(review_status or "pending", "pending_review")


class ProjectStatus(str, enum.Enum):
    REQUESTED = "REQUESTED"
    ESTIMATING = "ESTIMATING"
    AWARDED = "AWARDED"
    PLANNING = "PLANNING"
    ENGINEERING = "ENGINEERING"
    QC = "QC"
    CLIENT_REVIEW = "CLIENT_REVIEW"
    APPROVED = "APPROVED"
    EXECUTION = "EXECUTION"
    CLOSEOUT = "CLOSEOUT"
    ARCHIVED = "ARCHIVED"


class ProjectPriority(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ProjectRole(str, enum.Enum):
    MANAGER = "MANAGER"
    OPERATIONS = "OPERATIONS"
    ENGINEER = "ENGINEER"
    QC = "QC"
    FIELD = "FIELD"
    VIEWER = "VIEWER"


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(255), nullable=False, index=True)
    customer_code = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), nullable=True, index=True)
    phone = Column(String(50), nullable=True)
    billing_address = Column(Text, nullable=True)
    status = Column(String(30), default="ACTIVE", nullable=False)
    created_at = Column(DateTime, default=_now)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        Index("ix_projects_status_due", "status", "due_date"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    project_number = Column(String(30), unique=True, nullable=False, index=True)
    customer_id = Column(String(36), ForeignKey("customers.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    project_type = Column(String(80), nullable=True)
    site_location = Column(String(255), nullable=True)
    status = Column(Enum(ProjectStatus), default=ProjectStatus.REQUESTED, nullable=False, index=True)
    priority = Column(Enum(ProjectPriority), default=ProjectPriority.MEDIUM, nullable=False)
    manager_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    start_date = Column(Date, nullable=True)
    due_date = Column(Date, nullable=True)
    progress = Column(Float, default=0.0, nullable=False)

    # Restricted commercial fields: only returned to users with the finance permission.
    contract_value = Column(Float, nullable=True)
    budget = Column(Float, nullable=True)
    actual_cost = Column(Float, nullable=True)
    organization_id = Column(String(36), nullable=True, index=True)
    is_archived = Column(Boolean, default=False, nullable=False)

    # Stage 2 Post-Intake Review Workflow
    review_status = Column(String(50), default="pending", nullable=False, index=True)
    # Authoritative state machine (spec 1.3): see app/services/project_workflow.py
    workflow_state = Column(
        String(30),
        default=_default_workflow_state,
        server_default="pending_review",
        nullable=False,
        index=True,
    )
    reviewed_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    info_request_notes = Column(Text, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)

    version = Column(Integer, default=1, nullable=False)  # optimistic concurrency
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
    archived_at = Column(DateTime, nullable=True)


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    project_role = Column(Enum(ProjectRole), default=ProjectRole.VIEWER, nullable=False)
    access_scope = Column(String(50), nullable=True)
    granted_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    granted_at = Column(DateTime, default=_now)
    assigned_at = Column(DateTime, default=_now, nullable=True)
    assigned_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)


class CustomerUser(Base):
    """Links a CLIENT user to the customer organization they belong to."""
    __tablename__ = "customer_users"
    __table_args__ = (UniqueConstraint("customer_id", "user_id", name="uq_customer_user"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    customer_id = Column(String(36), ForeignKey("customers.id"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)


class ProjectClientShare(Base):
    """Explicit share of a project with a customer (clients see nothing without this)."""
    __tablename__ = "project_client_shares"
    __table_args__ = (UniqueConstraint("project_id", "customer_id", name="uq_project_client_share"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), nullable=False, index=True)
    customer_id = Column(String(36), ForeignKey("customers.id"), nullable=False, index=True)
    shared_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    shared_at = Column(DateTime, default=_now)

