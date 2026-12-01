"""Add Multi-Model AI Platform tables (ai_knowledge_documents, ai_knowledge_chunks, ai_gateway_logs, ai_drawing_inspections).

Revision ID: 0013_multi_model_ai_platform
Revises: 0012_learning_center
Create Date: 2026-11-25 16:50:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0013_multi_model_ai_platform"
down_revision = "0012_learning_center"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_knowledge_documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False, server_default="v1.0"),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column(
            "allowed_roles",
            sa.String(length=255),
            nullable=False,
            server_default="admin,product_engineer,team_lead,pm,project_manager,engineer,qc,qc_reviewer",
        ),
        sa.Column("s3_key", sa.String(length=512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_knowledge_documents_source_type", "ai_knowledge_documents", ["source_type"], unique=False)
    op.create_index("ix_ai_knowledge_documents_project_id", "ai_knowledge_documents", ["project_id"], unique=False)

    op.create_table(
        "ai_knowledge_chunks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False, server_default="v1.0"),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_location", sa.String(length=160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding_json", sa.Text(), nullable=True),
        sa.Column("sparse_keywords", sa.Text(), nullable=True),
        sa.Column(
            "access_scope",
            sa.String(length=255),
            nullable=False,
            server_default="admin,product_engineer,team_lead,pm,project_manager,engineer,qc,qc_reviewer",
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["ai_knowledge_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_knowledge_chunks_document_id", "ai_knowledge_chunks", ["document_id"], unique=False)

    op.create_table(
        "ai_gateway_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("user_role", sa.String(length=50), nullable=False, server_default="engineer"),
        sa.Column("request_category", sa.String(length=60), nullable=False),
        sa.Column("model_id", sa.String(length=120), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("work_order_id", sa.String(length=36), nullable=True),
        sa.Column("prompt_summary", sa.Text(), nullable=False),
        sa.Column("response_summary", sa.Text(), nullable=True),
        sa.Column("citations_json", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("uncertainty_flagged", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("escalated_to_question_id", sa.String(length=36), nullable=True),
        sa.Column("feedback_rating", sa.Integer(), nullable=True),
        sa.Column("feedback_comment", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="success"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_gateway_logs_user_id", "ai_gateway_logs", ["user_id"], unique=False)
    op.create_index("ix_ai_gateway_logs_request_category", "ai_gateway_logs", ["request_category"], unique=False)
    op.create_index("ix_ai_gateway_logs_model_id", "ai_gateway_logs", ["model_id"], unique=False)
    op.create_index("ix_ai_gateway_logs_project_id", "ai_gateway_logs", ["project_id"], unique=False)
    op.create_index("ix_ai_gateway_logs_work_order_id", "ai_gateway_logs", ["work_order_id"], unique=False)

    op.create_table(
        "ai_drawing_inspections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("work_order_id", sa.String(length=36), nullable=False),
        sa.Column("drawing_document_id", sa.String(length=36), nullable=True),
        sa.Column(
            "model_id",
            sa.String(length=120),
            nullable=False,
            server_default="Qwen/Qwen2.5-VL-7B-Instruct",
        ),
        sa.Column("sheet_title_detected", sa.String(length=255), nullable=True),
        sa.Column("dimensions_extracted_json", sa.Text(), nullable=True),
        sa.Column("materials_detected_json", sa.Text(), nullable=True),
        sa.Column("missing_annotations_json", sa.Text(), nullable=True),
        sa.Column("qc_101_precheck_json", sa.Text(), nullable=True),
        sa.Column("readiness_score", sa.Integer(), nullable=False, server_default="85"),
        sa.Column("is_preliminary", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("engineer_verified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("verified_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_drawing_inspections_work_order_id", "ai_drawing_inspections", ["work_order_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_ai_drawing_inspections_work_order_id", table_name="ai_drawing_inspections")
    op.drop_table("ai_drawing_inspections")

    op.drop_index("ix_ai_gateway_logs_work_order_id", table_name="ai_gateway_logs")
    op.drop_index("ix_ai_gateway_logs_project_id", table_name="ai_gateway_logs")
    op.drop_index("ix_ai_gateway_logs_model_id", table_name="ai_gateway_logs")
    op.drop_index("ix_ai_gateway_logs_request_category", table_name="ai_gateway_logs")
    op.drop_index("ix_ai_gateway_logs_user_id", table_name="ai_gateway_logs")
    op.drop_table("ai_gateway_logs")

    op.drop_index("ix_ai_knowledge_chunks_document_id", table_name="ai_knowledge_chunks")
    op.drop_table("ai_knowledge_chunks")

    op.drop_index("ix_ai_knowledge_documents_project_id", table_name="ai_knowledge_documents")
    op.drop_index("ix_ai_knowledge_documents_source_type", table_name="ai_knowledge_documents")
    op.drop_table("ai_knowledge_documents")
