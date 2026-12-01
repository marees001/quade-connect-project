"""Role dashboards work_orders columns and time_logs timer fields

Revision ID: 0006_role_dashboards_work_orders
Revises: 0005_work_orders_tasks
Create Date: 2026-11-23
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0006_role_dashboards_work_orders"
down_revision: Union[str, None] = "0005_work_orders_tasks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("work_orders") as batch_op:
        batch_op.add_column(sa.Column("room_name", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column("elevation_count", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.add_column(sa.Column("level", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("work_type", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("product_type", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("engineer_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("qc_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("estimated_engineer_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("estimated_qc_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("qc_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("drawing_document_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("drawing_file_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("drawing_mime_type", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("drawing_size_bytes", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("drawing_storage_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("drawing_uploaded_at", sa.DateTime(), nullable=True))
        batch_op.create_index("ix_work_orders_engineer_id", ["engineer_id"], unique=False)
        batch_op.create_index("ix_work_orders_qc_id", ["qc_id"], unique=False)

    with op.batch_alter_table("time_logs") as batch_op:
        batch_op.add_column(sa.Column("started_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("ended_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("is_running", sa.Boolean(), server_default=sa.text("0"), nullable=False)
        )
        batch_op.create_index("ix_time_logs_is_running", ["is_running"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("time_logs") as batch_op:
        batch_op.drop_index("ix_time_logs_is_running")
        batch_op.drop_column("is_running")
        batch_op.drop_column("ended_at")
        batch_op.drop_column("started_at")

    with op.batch_alter_table("work_orders") as batch_op:
        batch_op.drop_index("ix_work_orders_qc_id")
        batch_op.drop_index("ix_work_orders_engineer_id")
        batch_op.drop_column("drawing_uploaded_at")
        batch_op.drop_column("drawing_storage_path")
        batch_op.drop_column("drawing_size_bytes")
        batch_op.drop_column("drawing_mime_type")
        batch_op.drop_column("drawing_file_name")
        batch_op.drop_column("drawing_document_id")
        batch_op.drop_column("qc_notes")
        batch_op.drop_column("estimated_qc_hours")
        batch_op.drop_column("estimated_engineer_hours")
        batch_op.drop_column("qc_id")
        batch_op.drop_column("engineer_id")
        batch_op.drop_column("product_type")
        batch_op.drop_column("work_type")
        batch_op.drop_column("level")
        batch_op.drop_column("elevation_count")
        batch_op.drop_column("room_name")
