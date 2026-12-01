"""review_workflow

Revision ID: 0002_review_workflow
Revises: 0001_phase1_foundation
Create Date: 2026-11-19
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_review_workflow"
down_revision: Union[str, None] = "0001_phase1_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ---------------------------------------------------------
    # Add review-workflow & assignment columns non-destructively
    # so Phase 1 schema, data, FKs, and constraints remain intact.
    # ---------------------------------------------------------
    with op.batch_alter_table("projects") as batch_op:
        batch_op.add_column(sa.Column("actual_cost", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("organization_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("is_archived", sa.Boolean(), server_default=sa.text("0"), nullable=False)
        )
        batch_op.add_column(
            sa.Column("review_status", sa.String(length=50), server_default="pending", nullable=False)
        )
        batch_op.add_column(sa.Column("reviewed_by", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("rejection_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("info_request_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("submitted_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("started_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("project_members") as batch_op:
        batch_op.add_column(sa.Column("access_scope", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("assigned_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("assigned_by", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False)
        )

    with op.batch_alter_table("audit_events") as batch_op:
        batch_op.add_column(sa.Column("before_state", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("after_state", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("metadata", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("request_id", sa.String(length=100), nullable=True))

    # ---------------------------------------------------------
    # Create brand-new review, notification, and email log tables
    # ---------------------------------------------------------
    op.create_table(
        "project_reviews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reviewer_id", sa.String(length=36), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("entity_type", sa.String(length=50), nullable=True),
        sa.Column("entity_id", sa.String(length=36), nullable=True),
        sa.Column("action_url", sa.String(length=500), nullable=True),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )

    op.create_table(
        "email_log",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=500), nullable=True),
        sa.Column("body_preview", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), server_default="pending", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )

    op.create_index("idx_projects_review_status", "projects", ["review_status"])
    op.create_index("idx_project_reviews_project", "project_reviews", ["project_id"])
    op.create_index("idx_notifications_user", "notifications", ["user_id", "is_read"])
    op.create_index("idx_notifications_created", "notifications", ["created_at"])


def downgrade() -> None:
    op.drop_index("idx_notifications_created", table_name="notifications")
    op.drop_index("idx_notifications_user", table_name="notifications")
    op.drop_index("idx_project_reviews_project", table_name="project_reviews")
    op.drop_index("idx_projects_review_status", table_name="projects")

    op.drop_table("email_log")
    op.drop_table("notifications")
    op.drop_table("project_reviews")

    with op.batch_alter_table("audit_events") as batch_op:
        batch_op.drop_column("request_id")
        batch_op.drop_column("metadata")
        batch_op.drop_column("after_state")
        batch_op.drop_column("before_state")

    with op.batch_alter_table("project_members") as batch_op:
        batch_op.drop_column("is_active")
        batch_op.drop_column("assigned_by")
        batch_op.drop_column("assigned_at")
        batch_op.drop_column("access_scope")

    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_column("started_at")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("submitted_at")
        batch_op.drop_column("info_request_notes")
        batch_op.drop_column("rejection_reason")
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by")
        batch_op.drop_column("review_status")
        batch_op.drop_column("is_archived")
        batch_op.drop_column("organization_id")
        batch_op.drop_column("actual_cost")
