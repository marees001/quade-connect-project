"""Add Production Upgrade tables (project_folders, internal_qc_results).

Revision ID: 0014_production_upgrade
Revises: 0013_multi_model_ai_platform
Create Date: 2026-11-25 23:22:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0014_production_upgrade"
down_revision = "0013_multi_model_ai_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_folders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("parent_id", sa.String(length=36), nullable=True),
        sa.Column("s3_prefix", sa.String(length=512), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["project_folders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_folders_project_id", "project_folders", ["project_id"], unique=False)
    op.create_index("ix_project_folders_parent_id", "project_folders", ["parent_id"], unique=False)

    op.create_table(
        "internal_qc_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("work_order_id", sa.String(length=36), nullable=False),
        sa.Column("item_key", sa.String(length=60), nullable=False),
        sa.Column("item_label", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="Pending"),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("evidence", sa.String(length=255), nullable=True),
        sa.Column("checked_by", sa.String(length=36), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["checked_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("work_order_id", "item_key", name="uq_internal_qc_wo_item"),
    )
    op.create_index("ix_internal_qc_results_work_order_id", "internal_qc_results", ["work_order_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_internal_qc_results_work_order_id", table_name="internal_qc_results")
    op.drop_table("internal_qc_results")

    op.drop_index("ix_project_folders_parent_id", table_name="project_folders")
    op.drop_index("ix_project_folders_project_id", table_name="project_folders")
    op.drop_table("project_folders")
