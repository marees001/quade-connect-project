import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Text, DateTime, Integer, Float, ForeignKey, Boolean
)
from sqlalchemy.orm import relationship
from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectRoom(Base):
    """
    Scope Register Room item:
    Room Name, Room #, Level, Elevation Count, Arch Plan Ref, Arch Elevation Ref,
    Work Type, Product Type, Elevation Type, Mockup, Remark/RCP, Similar Type, Status.
    """
    __tablename__ = "project_rooms"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    room_name = Column(String(120), nullable=False)
    room_number = Column(String(60), nullable=False, index=True)
    level = Column(String(40), default="Level 01")
    elevation_count = Column(Integer, default=1)
    arch_plan_ref = Column(String(120), default="A-101.00")
    arch_elevation_ref = Column(String(120), default="A-201.00")
    work_type = Column(String(80), default="Architectural Millwork")
    product_type = Column(String(80), default="Wall Paneling & Casework")
    elevation_type = Column(String(80), default="Standard Joinery")
    mockup_required = Column(Boolean, default=False)
    mockup_status = Column(String(40), default="Pending")
    remark_rcp = Column(String(255), default="Reflected Ceiling Plan Clr 9'-6\"")
    similar_type = Column(String(60), default="Typ. Suite")
    status = Column(String(40), default="In Progress")
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    elevations = relationship("RoomElevation", back_populates="room", cascade="all, delete-orphan")


class RoomElevation(Base):
    """Individual elevations belonging to a room."""
    __tablename__ = "room_elevations"

    id = Column(String(36), primary_key=True, default=_uuid)
    room_id = Column(String(36), ForeignKey("project_rooms.id", ondelete="CASCADE"), nullable=False, index=True)
    elevation_code = Column(String(40), nullable=False)
    title = Column(String(120), nullable=False)
    arch_reference = Column(String(120), default="")
    work_type = Column(String(80), default="Wall Paneling")
    status = Column(String(40), default="In Progress")
    drawing_url = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=_now)

    room = relationship("ProjectRoom", back_populates="elevations")


class ProjectBlock(Base):
    """
    Block Creation Register:
    RFI Reference, Arch Ref/Name, MOD, Product Type, Quantity, Status,
    Planned Submission, Submitted On, Client Review Due, Approved On, Required On Site.
    """
    __tablename__ = "project_blocks"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    rfi_ref = Column(String(60), default="RFI-001")
    arch_ref_name = Column(String(140), nullable=False)
    mod = Column(String(60), default="MOD-A")
    product_type = Column(String(80), default="Casework")
    quantity = Column(Integer, default=1)
    quantity_unit = Column(String(20), default="EA")
    status = Column(String(40), default="In Progress")

    planned_submission_date = Column(DateTime, nullable=True)
    actual_submission_date = Column(DateTime, nullable=True)
    client_review_date = Column(DateTime, nullable=True)
    approval_date = Column(DateTime, nullable=True)
    required_on_site_date = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ProjectRFI(Base):
    """
    RFI / Change Management:
    RFI Reference, Affected Room/Elevation, Change Type, Count, Remark, Status,
    Created Date, Response Due Date, Responsible Party, Revision History.
    """
    __tablename__ = "project_rfis"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    rfi_number = Column(String(60), nullable=False, index=True)
    affected_room_elevation = Column(String(160), default="RM 101 / EL-A")
    change_type = Column(String(80), default="Design Clarification")
    affected_count = Column(Integer, default=1)
    remark = Column(Text, nullable=False)
    status = Column(String(40), default="Open")
    responsible_party = Column(String(80), default="Architect")
    response_due_date = Column(DateTime, nullable=True)
    revision_number = Column(Integer, default=1)
    client_action_required = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ProjectWorkstreamProgress(Base):
    """Visual progress tracking for the 5 workstreams: Block Creation, Elevation, 3D, 2D, QC."""
    __tablename__ = "project_workstream_progress"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    workstream = Column(String(40), nullable=False)
    status = Column(String(40), default="In Progress")
    completion_percentage = Column(Float, default=0.0)
    client_remarks = Column(Text, nullable=True)
    last_updated = Column(DateTime, default=_now, onupdate=_now)


class ClientApprovalRecord(Base):
    """Records client document review/approvals: Action, decision, comment, client user, timestamp."""
    __tablename__ = "client_approvals"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(String(36), nullable=True)
    document_name = Column(String(140), nullable=False)
    client_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    client_user_name = Column(String(100), default="Client")
    action = Column(String(40), nullable=False)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)


class ClientProfile(Base):
    """
    Client Profile entity:
    Client Name, Company Name, Email Address, Phone Number, Company Website,
    Project Name, Project Description, Start Date, Expected Deadline, Status.
    """
    __tablename__ = "client_profiles"

    id = Column(String(36), primary_key=True, default=_uuid)
    client_name = Column(String(140), nullable=False, index=True)
    company_name = Column(String(140), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    phone = Column(String(60), nullable=False)
    website = Column(String(255), nullable=True)
    project_name = Column(String(255), nullable=False)
    project_description = Column(Text, nullable=True)
    start_date = Column(DateTime, nullable=True)
    expected_deadline = Column(DateTime, nullable=True)
    status = Column(String(40), default="ACTIVE", nullable=False)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ClientSupportTicket(Base):
    """Client support inquiries submitted from the Knowledge Base & Help Center."""
    __tablename__ = "client_support_tickets"

    id = Column(String(36), primary_key=True, default=_uuid)
    ticket_number = Column(String(40), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    project_id = Column(String(36), nullable=True)
    project_name = Column(String(255), nullable=True)
    topic = Column(String(100), default="General Help")
    subject = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    status = Column(String(40), default="Open", nullable=False)
    created_at = Column(DateTime, default=_now)
