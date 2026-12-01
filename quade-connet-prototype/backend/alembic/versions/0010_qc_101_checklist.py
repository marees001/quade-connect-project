"""Create QC 101 Checklist tables (qc_checklist_categories, qc_checklist_items, qc_review_responses).

Revision ID: 0010_qc_101_checklist
Revises: 0009_millwork_wbs_breakdowns
Create Date: 2026-11-24 00:48:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0010_qc_101_checklist"
down_revision = "0009_millwork_wbs_breakdowns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "qc_checklist_categories",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_qc_checklist_categories_name"),
    )

    op.create_table(
        "qc_checklist_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("category_id", sa.String(length=36), nullable=False),
        sa.Column("item_text", sa.Text(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["qc_checklist_categories.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qc_checklist_items_category_id",
        "qc_checklist_items",
        ["category_id"],
        unique=False,
    )

    op.create_table(
        "qc_review_responses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("work_order_id", sa.String(length=36), nullable=False),
        sa.Column("checklist_item_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["work_order_id"],
            ["work_orders.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["checklist_item_id"],
            ["qc_checklist_items.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qc_review_responses_work_order_id",
        "qc_review_responses",
        ["work_order_id"],
        unique=False,
    )
    op.create_index(
        "ix_qc_review_responses_checklist_item_id",
        "qc_review_responses",
        ["checklist_item_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_qc_review_responses_checklist_item_id", table_name="qc_review_responses")
    op.drop_index("ix_qc_review_responses_work_order_id", table_name="qc_review_responses")
    op.drop_table("qc_review_responses")

    op.drop_index("ix_qc_checklist_items_category_id", table_name="qc_checklist_items")
    op.drop_table("qc_checklist_items")

    op.drop_table("qc_checklist_categories")
