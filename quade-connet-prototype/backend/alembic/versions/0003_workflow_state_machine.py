"""Stage 2 workflow state machine, new roles and spec FK/index parity

Revision ID: 0003_workflow_state_machine
Revises: 0002_review_workflow
Create Date: 2026-11-19
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0003_workflow_state_machine"
down_revision: Union[str, None] = "0002_review_workflow"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_ROLES = ("PRODUCT_ENGINEER", "TEAM_LEAD", "SALES", "HR")

# Backfill: projects already beyond intake are past review -> map Phase 1 status to the new machine.
_BACKFILL_STATUS_SQL = """
UPDATE projects SET
  review_status = 'approved',
  workflow_state = CASE status
    WHEN 'ESTIMATING' THEN 'approved'
    WHEN 'AWARDED' THEN 'approved'
    WHEN 'PLANNING' THEN 'team_assigned'
    WHEN 'ENGINEERING' THEN 'in_progress'
    WHEN 'QC' THEN 'qc_review'
    WHEN 'CLIENT_REVIEW' THEN 'client_review'
    WHEN 'APPROVED' THEN 'approved_released'
    WHEN 'EXECUTION' THEN 'production_field'
    WHEN 'CLOSEOUT' THEN 'closeout'
    WHEN 'ARCHIVED' THEN 'archived'
    ELSE 'approved' END
WHERE status <> 'REQUESTED' AND review_status = 'pending'
"""
_BACKFILL_REVIEW_SQL = """
UPDATE projects SET workflow_state = CASE review_status
    WHEN 'rejected' THEN 'rejected'
    WHEN 'info_requested' THEN 'info_requested'
    WHEN 'approved' THEN workflow_state
    WHEN 'draft' THEN 'draft'
    ELSE 'pending_review' END
WHERE status = 'REQUESTED' OR review_status IN ('rejected', 'info_requested', 'draft')
"""


def upgrade() -> None:
    bind = op.get_bind()

    # PostgreSQL native enum needs the new role labels (SQLite stores VARCHAR, nothing to do).
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for role in NEW_ROLES:
                op.execute(f"ALTER TYPE userrole ADD VALUE IF NOT EXISTS '{role}'")

    with op.batch_alter_table("projects") as batch_op:
        batch_op.add_column(
            sa.Column(
                "workflow_state",
                sa.String(length=30),
                server_default="pending_review",
                nullable=False,
            )
        )
        batch_op.create_index("ix_projects_workflow_state", ["workflow_state"], unique=False)

    op.execute(sa.text(_BACKFILL_STATUS_SQL))
    op.execute(sa.text(_BACKFILL_REVIEW_SQL))

    # Spec (database.sql) foreign keys that migration 0002 omitted.
    with op.batch_alter_table("projects") as batch_op:
        batch_op.create_foreign_key("fk_projects_reviewed_by_users", "users", ["reviewed_by"], ["id"])
    with op.batch_alter_table("project_reviews") as batch_op:
        batch_op.create_foreign_key("fk_project_reviews_reviewer_users", "users", ["reviewer_id"], ["id"])
    with op.batch_alter_table("notifications") as batch_op:
        batch_op.create_foreign_key(
            "fk_notifications_user_users", "users", ["user_id"], ["id"], ondelete="CASCADE"
        )
    with op.batch_alter_table("project_members") as batch_op:
        batch_op.create_foreign_key("fk_project_members_assigned_by_users", "users", ["assigned_by"], ["id"])

    # Spec: CREATE INDEX idx_notifications_created ON notifications(created_at DESC)
    op.drop_index("idx_notifications_created", table_name="notifications")
    op.create_index("idx_notifications_created", "notifications", [sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("idx_notifications_created", table_name="notifications")
    op.create_index("idx_notifications_created", "notifications", ["created_at"])

    with op.batch_alter_table("project_members") as batch_op:
        batch_op.drop_constraint("fk_project_members_assigned_by_users", type_="foreignkey")
    with op.batch_alter_table("notifications") as batch_op:
        batch_op.drop_constraint("fk_notifications_user_users", type_="foreignkey")
    with op.batch_alter_table("project_reviews") as batch_op:
        batch_op.drop_constraint("fk_project_reviews_reviewer_users", type_="foreignkey")
    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_constraint("fk_projects_reviewed_by_users", type_="foreignkey")

    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_index("ix_projects_workflow_state")
        batch_op.drop_column("workflow_state")
    # NOTE: PostgreSQL enum labels cannot be removed; the extra roles are harmless on downgrade.
