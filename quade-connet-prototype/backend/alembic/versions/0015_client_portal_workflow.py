"""Add Client Portal and Project Workflow Extension tables.

Revision ID: 0015_client_portal_workflow
Revises: 0014_production_upgrade
Create Date: 2026-11-26 11:40:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0015_client_portal_workflow"
down_revision = "0014_production_upgrade"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "project_rooms" not in existing:
        op.create_table(
            "project_rooms",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("room_name", sa.String(length=120), nullable=False),
            sa.Column("room_number", sa.String(length=60), nullable=False),
            sa.Column("level", sa.String(length=40), nullable=True),
            sa.Column("elevation_count", sa.Integer(), nullable=True),
            sa.Column("arch_plan_ref", sa.String(length=120), nullable=True),
            sa.Column("arch_elevation_ref", sa.String(length=120), nullable=True),
            sa.Column("work_type", sa.String(length=80), nullable=True),
            sa.Column("product_type", sa.String(length=80), nullable=True),
            sa.Column("elevation_type", sa.String(length=80), nullable=True),
            sa.Column("mockup_required", sa.Boolean(), nullable=True),
            sa.Column("mockup_status", sa.String(length=40), nullable=True),
            sa.Column("remark_rcp", sa.String(length=255), nullable=True),
            sa.Column("similar_type", sa.String(length=60), nullable=True),
            sa.Column("status", sa.String(length=40), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_rooms_project_id", "project_rooms", ["project_id"], unique=False)
        op.create_index("ix_project_rooms_room_number", "project_rooms", ["room_number"], unique=False)

    if "room_elevations" not in existing:
        op.create_table(
            "room_elevations",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("room_id", sa.String(length=36), nullable=False),
            sa.Column("elevation_code", sa.String(length=40), nullable=False),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("arch_reference", sa.String(length=120), nullable=True),
            sa.Column("work_type", sa.String(length=80), nullable=True),
            sa.Column("status", sa.String(length=40), nullable=True),
            sa.Column("drawing_url", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["room_id"], ["project_rooms.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_room_elevations_room_id", "room_elevations", ["room_id"], unique=False)

    if "project_blocks" not in existing:
        op.create_table(
            "project_blocks",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("rfi_ref", sa.String(length=60), nullable=True),
            sa.Column("arch_ref_name", sa.String(length=140), nullable=False),
            sa.Column("mod", sa.String(length=60), nullable=True),
            sa.Column("product_type", sa.String(length=80), nullable=True),
            sa.Column("quantity", sa.Integer(), nullable=True),
            sa.Column("quantity_unit", sa.String(length=20), nullable=True),
            sa.Column("status", sa.String(length=40), nullable=True),
            sa.Column("planned_submission_date", sa.DateTime(), nullable=True),
            sa.Column("actual_submission_date", sa.DateTime(), nullable=True),
            sa.Column("client_review_date", sa.DateTime(), nullable=True),
            sa.Column("approval_date", sa.DateTime(), nullable=True),
            sa.Column("required_on_site_date", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_blocks_project_id", "project_blocks", ["project_id"], unique=False)

    if "project_rfis" not in existing:
        op.create_table(
            "project_rfis",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("rfi_number", sa.String(length=60), nullable=False),
            sa.Column("affected_room_elevation", sa.String(length=160), nullable=True),
            sa.Column("change_type", sa.String(length=80), nullable=True),
            sa.Column("affected_count", sa.Integer(), nullable=True),
            sa.Column("remark", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=40), nullable=True),
            sa.Column("responsible_party", sa.String(length=80), nullable=True),
            sa.Column("response_due_date", sa.DateTime(), nullable=True),
            sa.Column("revision_number", sa.Integer(), nullable=True),
            sa.Column("client_action_required", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_rfis_project_id", "project_rfis", ["project_id"], unique=False)
        op.create_index("ix_project_rfis_rfi_number", "project_rfis", ["rfi_number"], unique=False)

    if "project_workstream_progress" not in existing:
        op.create_table(
            "project_workstream_progress",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("workstream", sa.String(length=40), nullable=False),
            sa.Column("status", sa.String(length=40), nullable=True),
            sa.Column("completion_percentage", sa.Float(), nullable=True),
            sa.Column("client_remarks", sa.Text(), nullable=True),
            sa.Column("last_updated", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_workstream_progress_project_id", "project_workstream_progress", ["project_id"], unique=False)

    if "client_approvals" not in existing:
        op.create_table(
            "client_approvals",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("document_id", sa.String(length=36), nullable=True),
            sa.Column("document_name", sa.String(length=140), nullable=False),
            sa.Column("client_user_id", sa.String(length=36), nullable=False),
            sa.Column("client_user_name", sa.String(length=100), nullable=True),
            sa.Column("action", sa.String(length=40), nullable=False),
            sa.Column("comment", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["client_user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_client_approvals_project_id", "client_approvals", ["project_id"], unique=False)

    if "client_profiles" not in existing:
        op.create_table(
            "client_profiles",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("client_name", sa.String(length=140), nullable=False),
            sa.Column("company_name", sa.String(length=140), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("phone", sa.String(length=60), nullable=False),
            sa.Column("website", sa.String(length=255), nullable=True),
            sa.Column("project_name", sa.String(length=255), nullable=False),
            sa.Column("project_description", sa.Text(), nullable=True),
            sa.Column("start_date", sa.DateTime(), nullable=True),
            sa.Column("expected_deadline", sa.DateTime(), nullable=True),
            sa.Column("status", sa.String(length=40), nullable=False, server_default="ACTIVE"),
            sa.Column("created_by", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_client_profiles_client_name", "client_profiles", ["client_name"], unique=False)
        op.create_index("ix_client_profiles_company_name", "client_profiles", ["company_name"], unique=False)
        op.create_index("ix_client_profiles_email", "client_profiles", ["email"], unique=False)

    if "client_support_tickets" not in existing:
        op.create_table(
            "client_support_tickets",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("ticket_number", sa.String(length=40), nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=True),
            sa.Column("project_name", sa.String(length=255), nullable=True),
            sa.Column("topic", sa.String(length=100), nullable=True),
            sa.Column("subject", sa.String(length=255), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=40), nullable=False, server_default="Open"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_client_support_tickets_user_id", "client_support_tickets", ["user_id"], unique=False)

    if "project_estimations" not in existing:
        op.create_table(
            "project_estimations",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("material_cost", sa.Float(), nullable=False, server_default="0"),
            sa.Column("material_notes", sa.Text(), nullable=True),
            sa.Column("total_quantity", sa.Float(), nullable=False, server_default="0"),
            sa.Column("quantity_summary", sa.Text(), nullable=True),
            sa.Column("labour_hours", sa.Float(), nullable=False, server_default="0"),
            sa.Column("labour_cost", sa.Float(), nullable=False, server_default="0"),
            sa.Column("total_estimated_cost", sa.Float(), nullable=False, server_default="0"),
            sa.Column("estimated_duration_days", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("internal_notes", sa.Text(), nullable=True),
            sa.Column("client_notes", sa.Text(), nullable=True),
            sa.Column("publish_status", sa.String(length=30), nullable=False, server_default="Draft"),
            sa.Column("published_snapshot", sa.Text(), nullable=True),
            sa.Column("updated_by", sa.String(length=36), nullable=True),
            sa.Column("approved_by", sa.String(length=36), nullable=True),
            sa.Column("published_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("project_id"),
        )
        op.create_index("ix_project_estimations_project_id", "project_estimations", ["project_id"], unique=True)
        op.create_index("ix_project_estimations_publish_status", "project_estimations", ["publish_status"], unique=False)

    if "project_milestones" not in existing:
        op.create_table(
            "project_milestones",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("phase", sa.String(length=80), nullable=False, server_default="Planning"),
            sa.Column("assigned_to", sa.String(length=36), nullable=True),
            sa.Column("start_date", sa.Date(), nullable=True),
            sa.Column("end_date", sa.Date(), nullable=True),
            sa.Column("progress", sa.Float(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=40), nullable=False, server_default="Pending"),
            sa.Column("publish_status", sa.String(length=30), nullable=False, server_default="Draft"),
            sa.Column("is_client_visible", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("published_snapshot", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["assigned_to"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_milestones_project_id", "project_milestones", ["project_id"], unique=False)
        op.create_index("ix_project_milestones_publish_status", "project_milestones", ["publish_status"], unique=False)

    if "project_updates" not in existing:
        op.create_table(
            "project_updates",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("update_type", sa.String(length=40), nullable=False, server_default="Progress"),
            sa.Column("author_id", sa.String(length=36), nullable=True),
            sa.Column("publish_status", sa.String(length=30), nullable=False, server_default="Published"),
            sa.Column("published_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["author_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_updates_project_id", "project_updates", ["project_id"], unique=False)

    if "project_approval_history" not in existing:
        op.create_table(
            "project_approval_history",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("entity_type", sa.String(length=40), nullable=False),
            sa.Column("entity_id", sa.String(length=36), nullable=True),
            sa.Column("action", sa.String(length=40), nullable=False),
            sa.Column("actor_id", sa.String(length=36), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_project_approval_history_project_id", "project_approval_history", ["project_id"], unique=False)
        op.create_index("ix_approval_hist_proj_created", "project_approval_history", ["project_id", "created_at"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    # Drop indexes before dropping tables, strictly in reverse child-to-parent order.
    tables_and_indexes = [
        ("project_approval_history", ["ix_approval_hist_proj_created", "ix_project_approval_history_project_id"]),
        ("project_updates", ["ix_project_updates_project_id"]),
        ("project_milestones", ["ix_project_milestones_publish_status", "ix_project_milestones_project_id"]),
        ("project_estimations", ["ix_project_estimations_publish_status", "ix_project_estimations_project_id"]),
        ("client_support_tickets", ["ix_client_support_tickets_user_id"]),
        ("client_profiles", ["ix_client_profiles_email", "ix_client_profiles_company_name", "ix_client_profiles_client_name"]),
        ("client_approvals", ["ix_client_approvals_project_id"]),
        ("project_workstream_progress", ["ix_project_workstream_progress_project_id"]),
        ("project_rfis", ["ix_project_rfis_rfi_number", "ix_project_rfis_project_id"]),
        ("project_blocks", ["ix_project_blocks_project_id"]),
        ("room_elevations", ["ix_room_elevations_room_id"]),
        ("project_rooms", ["ix_project_rooms_room_number", "ix_project_rooms_project_id"]),
    ]

    for table, indexes in tables_and_indexes:
        if table not in existing:
            continue
        existing_indexes = {idx["name"] for idx in inspector.get_indexes(table)}
        for idx_name in indexes:
            if idx_name in existing_indexes:
                op.drop_index(idx_name, table_name=table)
        op.drop_table(table)
