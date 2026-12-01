"""Add work_order_documents table for Engineering S3 drafting drawings

Revision ID: 0007_work_order_documents
Revises: 0006_role_dashboards_work_orders
Create Date: 2026-11-23
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0007_work_order_documents"
down_revision: Union[str, None] = "0006_role_dashboards_work_orders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "work_order_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "work_order_id",
            sa.String(length=36),
            sa.ForeignKey("work_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("s3_key", sa.String(length=500), nullable=False),
        sa.Column("file_size", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "mime_type",
            sa.String(length=120),
            server_default="application/pdf",
            nullable=False,
        ),
        sa.Column("uploaded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_work_order_documents_work_order_id",
        "work_order_documents",
        ["work_order_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_work_order_documents_work_order_id", table_name="work_order_documents")
    op.drop_table("work_order_documents")
