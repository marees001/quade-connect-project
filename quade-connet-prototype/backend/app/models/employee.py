import uuid
from datetime import datetime, timezone
from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class EmployeeQuestion(Base):
    __tablename__ = "employee_questions"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    work_order_id = Column(String(36), ForeignKey("work_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="Open", index=True)  # Open, In Progress, Resolved
    is_blocking = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_now, nullable=False)

    messages = relationship(
        "QuestionMessage",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="QuestionMessage.created_at.asc()",
    )


class QuestionMessage(Base):
    __tablename__ = "question_messages"

    id = Column(String(36), primary_key=True, default=_uuid)
    question_id = Column(
        String(36),
        ForeignKey("employee_questions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message = Column(Text, nullable=False)
    attachment_url = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    question = relationship("EmployeeQuestion", back_populates="messages")


class EmployeeAchievement(Base):
    __tablename__ = "employee_achievements"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    achievement_type = Column(String(100), nullable=False)
    awarded_at = Column(DateTime, default=_now, nullable=False)


class LearningCourse(Base):
    __tablename__ = "learning_courses"

    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    video_url = Column(String(512), nullable=False)
    category = Column(String(100), nullable=False, default="Millwork Engineering", index=True)
    duration_minutes = Column(Integer, nullable=False, default=15)
    thumbnail_label = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    enrollments = relationship(
        "EmployeeEnrollment",
        back_populates="course",
        cascade="all, delete-orphan",
    )


class EmployeeEnrollment(Base):
    __tablename__ = "employee_enrollments"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(
        String(36),
        ForeignKey("learning_courses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_by = Column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status = Column(String(50), nullable=False, default="In Progress", index=True)  # Assigned, In Progress, Completed
    progress = Column(Integer, nullable=False, default=0)  # 0 to 100
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    course = relationship("LearningCourse", back_populates="enrollments")


class AIKnowledgeDocument(Base):
    __tablename__ = "ai_knowledge_documents"

    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(255), nullable=False)
    source_type = Column(String(80), nullable=False, index=True)  # SOP, Arch Spec, Material/Finish, Hardware, Drawing Standard, QC Checklist, Project Ref, Training
    version = Column(String(40), nullable=False, default="v1.0")
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    allowed_roles = Column(
        String(255),
        nullable=False,
        default="admin,product_engineer,team_lead,pm,project_manager,engineer,qc,qc_reviewer",
    )
    s3_key = Column(String(512), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    chunks = relationship(
        "AIKnowledgeChunk",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="AIKnowledgeChunk.chunk_index.asc()",
    )


class AIKnowledgeChunk(Base):
    __tablename__ = "ai_knowledge_chunks"

    id = Column(String(36), primary_key=True, default=_uuid)
    document_id = Column(
        String(36),
        ForeignKey("ai_knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = Column(String(40), nullable=False, default="v1.0")
    chunk_index = Column(Integer, nullable=False, default=0)
    source_location = Column(String(160), nullable=False)
    content = Column(Text, nullable=False)
    embedding_json = Column(Text, nullable=True)
    embedding_vector = Column(Vector(1024).with_variant(Text(), "sqlite"), nullable=True)
    sparse_keywords = Column(Text, nullable=True)
    access_scope = Column(
        String(255),
        nullable=False,
        default="admin,product_engineer,team_lead,pm,project_manager,engineer,qc,qc_reviewer",
    )
    created_at = Column(DateTime, default=_now, nullable=False)

    document = relationship("AIKnowledgeDocument", back_populates="chunks")


class AIGatewayLog(Base):
    __tablename__ = "ai_gateway_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    user_role = Column(String(50), nullable=False, default="engineer")
    request_category = Column(String(60), nullable=False, index=True)  # ask_quade_ai, bge_m3_rag, drawing_vision_vl, dev_coder_assistant
    model_id = Column(String(120), nullable=False, index=True)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    work_order_id = Column(String(36), ForeignKey("work_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    prompt_summary = Column(Text, nullable=False)
    response_summary = Column(Text, nullable=True)
    citations_json = Column(Text, nullable=True)
    latency_ms = Column(Float, nullable=False, default=0.0)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Float, nullable=False, default=0.0)
    uncertainty_flagged = Column(Boolean, nullable=False, default=False)
    escalated_to_question_id = Column(String(36), nullable=True)
    feedback_rating = Column(Integer, nullable=True)  # 1 (helpful) or -1 (needs improvement)
    feedback_comment = Column(Text, nullable=True)
    status = Column(String(40), nullable=False, default="success")
    created_at = Column(DateTime, default=_now, nullable=False)


class AIDrawingInspection(Base):
    __tablename__ = "ai_drawing_inspections"

    id = Column(String(36), primary_key=True, default=_uuid)
    work_order_id = Column(
        String(36),
        ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    drawing_document_id = Column(String(36), nullable=True)
    model_id = Column(String(120), nullable=False, default="Qwen/Qwen2.5-VL-7B-Instruct")
    sheet_title_detected = Column(String(255), nullable=True)
    dimensions_extracted_json = Column(Text, nullable=True)
    materials_detected_json = Column(Text, nullable=True)
    missing_annotations_json = Column(Text, nullable=True)
    qc_101_precheck_json = Column(Text, nullable=True)
    readiness_score = Column(Integer, nullable=False, default=85)
    is_preliminary = Column(Boolean, nullable=False, default=True)
    engineer_verified = Column(Boolean, nullable=False, default=False)
    verified_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class DailyLog(Base):
    """Phase 9.1: Employee Daily Check-In / Check-Out & EOD Summary Log."""

    __tablename__ = "daily_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    morning_plan = Column(Text, nullable=True)
    eod_summary = Column(Text, nullable=True)
    incomplete_reason = Column(String(120), nullable=True)
    total_hours = Column(Float, nullable=False, default=0.0)
    status = Column(String(32), nullable=False, default="Working", index=True)  # 'Working' | 'Completed'
    check_in_at = Column(DateTime, default=_now, nullable=False)
    check_out_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class SnapShort(Base):
    """Phase 9 Part 2A: Quick 1-sentence team status updates (Snap Shorts)."""

    __tablename__ = "snap_shorts"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(String(36), nullable=True, index=True)
    author_name = Column(String(160), nullable=False)
    author_role = Column(String(60), nullable=False, default="USER")
    content = Column(String(280), nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)

