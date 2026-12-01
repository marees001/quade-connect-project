"""Millwork Engineering WBS Breakdown model, WorkOrder master fields, and TimeLog breakdown_id

Revision ID: 0009_millwork_wbs_breakdowns
Revises: 0008_unified_project_workspace
Create Date: 2026-11-23
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0009_millwork_wbs_breakdowns"
down_revision: Union[str, None] = "0008_unified_project_workspace"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("work_orders") as batch_op:
        batch_op.add_column(sa.Column("rfi_ref", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("arch_plan_ref", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("arch_elevation_ref", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("mod_number", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("room_number", sa.String(length=80), nullable=True))
        batch_op.add_column(
            sa.Column("quantity", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.add_column(
            sa.Column("is_mockup", sa.Boolean(), server_default=sa.text("0"), nullable=False)
        )
        batch_op.add_column(sa.Column("remarks", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("similar_elevation_ref", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("assigned_2d_engineer_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("assigned_qc_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("eng_planned_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("qc_planned_date", sa.Date(), nullable=True))
        batch_op.add_column(
            sa.Column("eng_estimated_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("qc_estimated_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("eng_actual_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("qc_actual_hours", sa.Float(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("priority", sa.String(length=40), server_default="MEDIUM", nullable=False)
        )
        batch_op.add_column(
            sa.Column("eng_status", sa.String(length=50), server_default="Pending", nullable=False)
        )
        batch_op.add_column(
            sa.Column("qc_status", sa.String(length=50), server_default="Pending", nullable=False)
        )
        batch_op.add_column(sa.Column("estimation_snapshot", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("updated_by", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_work_orders_assigned_qc_id", ["assigned_qc_id"], unique=False)
        batch_op.create_index("ix_work_orders_eng_status", ["eng_status"], unique=False)
        batch_op.create_index("ix_work_orders_qc_status", ["qc_status"], unique=False)

    op.create_table(
        "work_order_breakdowns",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "work_order_id",
            sa.String(length=36),
            sa.ForeignKey("work_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "category",
            sa.String(length=40),
            server_default="engineering",
            nullable=False,
        ),
        sa.Column("task_name", sa.String(length=160), nullable=False),
        sa.Column(
            "assigned_engineer_id",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "assigned_qc_id",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("estimated_hours", sa.Float(), server_default="0", nullable=False),
        sa.Column("actual_hours", sa.Float(), server_default="0", nullable=False),
        sa.Column("planned_date", sa.Date(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=50), server_default="Pending", nullable=False),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("sequence_order", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_wo_breakdowns_work_order_id", "work_order_breakdowns", ["work_order_id"], unique=False
    )
    op.create_index(
        "ix_wo_breakdowns_category", "work_order_breakdowns", ["category"], unique=False
    )
    op.create_index(
        "ix_wo_breakdowns_status", "work_order_breakdowns", ["status"], unique=False
    )

    with op.batch_alter_table("time_logs") as batch_op:
        batch_op.add_column(sa.Column("breakdown_id", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_time_logs_breakdown_id", ["breakdown_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("time_logs") as batch_op:
        batch_op.drop_index("ix_time_logs_breakdown_id")
        batch_op.drop_column("breakdown_id")

    op.drop_index("ix_wo_breakdowns_status", table_name="work_order_breakdowns")
    op.drop_index("ix_wo_breakdowns_category", table_name="work_order_breakdowns")
    op.drop_index("ix_wo_breakdowns_work_order_id", table_name="work_order_breakdowns")
    op.drop_table("work_order_breakdowns")

    with op.batch_alter_table("work_orders") as batch_op:
        batch_op.drop_index("ix_work_orders_qc_status")
        batch_op.drop_index("ix_work_orders_eng_status")
        batch_op.drop_index("ix_work_orders_assigned_qc_id")
        batch_op.drop_column("updated_by")
        batch_op.drop_column("estimation_snapshot")
        batch_op.drop_column("qc_status")
        batch_op.drop_column("eng_status")
        batch_op.drop_column("priority")
        batch_op.drop_column("qc_actual_hours")
        batch_op.drop_column("eng_actual_hours")
        batch_op.drop_column("qc_estimated_hours")
        batch_op.drop_column("eng_estimated_hours")
        batch_op.drop_column("qc_planned_date")
        batch_op.drop_column("eng_planned_date")
        batch_op.drop_column("assigned_qc_id")
        batch_op.drop_column("assigned_2d_engineer_id")
        batch_op.drop_column("similar_elevation_ref")
        batch_op.drop_column("remarks")
        batch_op.drop_column("is_mockup")
        batch_op.drop_column("quantity")
        batch_op.drop_column("room_number")
        batch_op.drop_column("mod_number")
        batch_op.drop_column("arch_elevation_ref")
        batch_op.drop_column("arch_plan_ref")
        batch_op.drop_column("rfi_ref")
