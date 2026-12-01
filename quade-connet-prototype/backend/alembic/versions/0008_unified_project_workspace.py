"""Unified Project Workspace schema: work_orders fields, time_logs timer columns, project_documents, project_notes

Revision ID: 0008_unified_project_workspace
Revises: 0007_work_order_documents
Create Date: 2026-11-23
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0008_unified_project_workspace"
down_revision: Union[str, None] = "0007_work_order_documents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("work_orders") as batch_op:
        batch_op.add_column(sa.Column("code", sa.String(length=50), nullable=True))
        batch_op.add_column(
            sa.Column("estimated_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("sheet_id", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("assigned_engineer_id", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_work_orders_code", ["code"], unique=False)
        batch_op.create_index("ix_work_orders_sheet_id", ["sheet_id"], unique=False)
        batch_op.create_index(
            "ix_work_orders_assigned_engineer_id", ["assigned_engineer_id"], unique=False
        )

    with op.batch_alter_table("time_logs") as batch_op:
        batch_op.add_column(sa.Column("start_time", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("end_time", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("duration_minutes", sa.Float(), nullable=True))

    op.create_table(
        "project_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("folder_type", sa.String(length=40), nullable=False),
        sa.Column("sheet_id", sa.String(length=80), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("s3_key", sa.String(length=500), nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_project_documents_project_id", "project_documents", ["project_id"], unique=False
    )
    op.create_index(
        "ix_project_documents_folder_type", "project_documents", ["folder_type"], unique=False
    )
    op.create_index(
        "ix_project_documents_sheet_id", "project_documents", ["sheet_id"], unique=False
    )

    op.create_table(
        "project_notes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("content", sa.Text(), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_project_notes_project_id", "project_notes", ["project_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_project_notes_project_id", table_name="project_notes")
    op.drop_table("project_notes")

    op.drop_index("ix_project_documents_sheet_id", table_name="project_documents")
    op.drop_index("ix_project_documents_folder_type", table_name="project_documents")
    op.drop_index("ix_project_documents_project_id", table_name="project_documents")
    op.drop_table("project_documents")

    with op.batch_alter_table("time_logs") as batch_op:
        batch_op.drop_column("duration_minutes")
        batch_op.drop_column("end_time")
        batch_op.drop_column("start_time")

    with op.batch_alter_table("work_orders") as batch_op:
        batch_op.drop_index("ix_work_orders_assigned_engineer_id")
        batch_op.drop_index("ix_work_orders_sheet_id")
        batch_op.drop_index("ix_work_orders_code")
        batch_op.drop_column("assigned_engineer_id")
        batch_op.drop_column("sheet_id")
        batch_op.drop_column("estimated_hours")
        batch_op.drop_column("code")
