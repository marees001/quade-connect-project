"""Phase 1 foundation schema for QUADE CONNECT (Master Spec Section 11).

Revision ID: 0001_phase1_foundation
Revises:
Create Date: 2026-11-19
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0001_phase1_foundation"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


USER_ROLE_ENUM = sa.Enum(
    "ADMIN",
    "CLIENT",
    "USER",
    "PROJECT_MANAGER",
    "OPERATIONS_HEAD",
    "ENGINEER",
    "QC_REVIEWER",
    "FIELD",
    "FINANCE",
    name="userrole",
)
PROJECT_STATUS_ENUM = sa.Enum(
    "REQUESTED",
    "ESTIMATING",
    "AWARDED",
    "PLANNING",
    "ENGINEERING",
    "QC",
    "CLIENT_REVIEW",
    "APPROVED",
    "EXECUTION",
    "CLOSEOUT",
    "ARCHIVED",
    name="projectstatus",
)
PROJECT_PRIORITY_ENUM = sa.Enum("LOW", "MEDIUM", "HIGH", "CRITICAL", name="projectpriority")
PROJECT_ROLE_ENUM = sa.Enum("MANAGER", "OPERATIONS", "ENGINEER", "QC", "FIELD", "VIEWER", name="projectrole")
UPLOAD_STATUS_ENUM = sa.Enum("PENDING", "UPLOADED", "FAILED", name="uploadstatus")
CHANNEL_TYPE_ENUM = sa.Enum("TEAM", "CLIENT", "ITEM", name="channeltype")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", USER_ROLE_ENUM, nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_phone", "users", ["phone"], unique=True)

    op.create_table(
        "roles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_roles_name", "roles", ["name"], unique=True)

    op.create_table(
        "permissions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("code", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
    )
    op.create_index("ix_permissions_code", "permissions", ["code"], unique=True)

    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.String(length=36), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "permission_id", sa.String(length=36), sa.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
        ),
    )

    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", sa.String(length=36), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("assigned_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "customers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("customer_code", sa.String(length=50), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_customers_name", "customers", ["name"], unique=False)
    op.create_index("ix_customers_customer_code", "customers", ["customer_code"], unique=True)
    op.create_index("ix_customers_email", "customers", ["email"], unique=False)

    op.create_table(
        "customer_users",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("customer_id", sa.String(length=36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.UniqueConstraint("customer_id", "user_id", name="uq_customer_user"),
    )
    op.create_index("ix_customer_users_customer_id", "customer_users", ["customer_id"], unique=False)
    op.create_index("ix_customer_users_user_id", "customer_users", ["user_id"], unique=False)

    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_number", sa.String(length=30), nullable=False),
        sa.Column("customer_id", sa.String(length=36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("project_type", sa.String(length=80), nullable=True),
        sa.Column("site_location", sa.String(length=255), nullable=True),
        sa.Column("status", PROJECT_STATUS_ENUM, nullable=False),
        sa.Column("priority", PROJECT_PRIORITY_ENUM, nullable=False),
        sa.Column("manager_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("progress", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("contract_value", sa.Float(), nullable=True),
        sa.Column("budget", sa.Float(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_projects_project_number", "projects", ["project_number"], unique=True)
    op.create_index("ix_projects_customer_id", "projects", ["customer_id"], unique=False)
    op.create_index("ix_projects_status", "projects", ["status"], unique=False)
    op.create_index("ix_projects_manager_id", "projects", ["manager_id"], unique=False)
    op.create_index("ix_projects_status_due", "projects", ["status", "due_date"], unique=False)

    op.create_table(
        "project_members",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("project_role", PROJECT_ROLE_ENUM, nullable=False),
        sa.Column("granted_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("granted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_member"),
    )
    op.create_index("ix_project_members_project_id", "project_members", ["project_id"], unique=False)
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"], unique=False)

    op.create_table(
        "project_client_shares",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("customer_id", sa.String(length=36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("shared_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("shared_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("project_id", "customer_id", name="uq_project_client_share"),
    )
    op.create_index("ix_project_client_shares_project_id", "project_client_shares", ["project_id"], unique=False)
    op.create_index("ix_project_client_shares_customer_id", "project_client_shares", ["customer_id"], unique=False)

    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_audit_events_actor_id", "audit_events", ["actor_id"], unique=False)
    op.create_index("ix_audit_events_action", "audit_events", ["action"], unique=False)
    op.create_index("ix_audit_events_project_id", "audit_events", ["project_id"], unique=False)
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"], unique=False)
    op.create_index("ix_audit_entity", "audit_events", ["entity_type", "entity_id"], unique=False)

    op.create_table(
        "oauth_tokens",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("account_label", sa.String(length=120), nullable=False, server_default="default"),
        sa.Column("access_token_encrypted", sa.Text(), nullable=False),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=False),
        sa.Column("token_type", sa.String(length=32), nullable=False, server_default="bearer"),
        sa.Column("scope", sa.String(length=255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("external_user_id", sa.String(length=120), nullable=True),
        sa.Column("external_user_email", sa.String(length=255), nullable=True),
        sa.Column("external_user_name", sa.String(length=255), nullable=True),
        sa.Column("connected_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "account_label", name="uq_oauth_provider_account"),
    )
    op.create_index("ix_oauth_tokens_provider", "oauth_tokens", ["provider"], unique=False)

    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(length=120), nullable=False, server_default="GENERAL"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("is_client_visible", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_project_id", "documents", ["project_id"], unique=False)
    op.create_index("ix_documents_category", "documents", ["category"], unique=False)

    op.create_table(
        "document_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "document_id", sa.String(length=36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("object_key", sa.String(length=1024), nullable=False),
        sa.Column("bucket", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=150), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("sha256_checksum", sa.String(length=128), nullable=True),
        sa.Column("upload_status", UPLOAD_STATUS_ENUM, nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("document_id", "version_number", name="uq_document_version_number"),
    )
    op.create_index("ix_document_versions_document_id", "document_versions", ["document_id"], unique=False)
    op.create_index("ix_document_versions_upload_status", "document_versions", ["upload_status"], unique=False)

    op.create_table(
        "work_orders",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("wo_number", sa.String(length=50), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("stage", sa.String(length=50), nullable=False, server_default="Draft"),
        sa.Column("budget_hours", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("actual_hours", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("assigned_to", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("assigned_lead", sa.String(length=120), nullable=True),
        sa.Column("drawing_ref", sa.String(length=120), nullable=True),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_work_orders_project_id", "work_orders", ["project_id"], unique=False)
    op.create_index("ix_work_orders_wo_number", "work_orders", ["wo_number"], unique=True)
    op.create_index("ix_work_orders_stage", "work_orders", ["stage"], unique=False)

    op.create_table(
        "drawings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_order_id", sa.String(length=36), sa.ForeignKey("work_orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("drawing_number", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("version_set", sa.String(length=120), nullable=False, server_default="REV 00"),
        sa.Column("tags", sa.String(length=255), nullable=True),
        sa.Column("elevation_title", sa.String(length=255), nullable=True),
        sa.Column("modules_desc", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="DRAFT"),
        sa.Column("current_revision", sa.String(length=30), nullable=False, server_default="REV00"),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "drawing_number", name="uq_project_drawing_number"),
    )
    op.create_index("ix_drawings_project_id", "drawings", ["project_id"], unique=False)
    op.create_index("ix_drawings_work_order_id", "drawings", ["work_order_id"], unique=False)
    op.create_index("ix_drawings_status", "drawings", ["status"], unique=False)

    op.create_table(
        "drawing_revisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("drawing_id", sa.String(length=36), sa.ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision_code", sa.String(length=30), nullable=False),
        sa.Column("document_id", sa.String(length=36), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="DRAFT"),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_drawing_revisions_drawing_id", "drawing_revisions", ["drawing_id"], unique=False)

    op.create_table(
        "rate_history",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("role_name", sa.String(length=120), nullable=False),
        sa.Column("hourly_rate", sa.Float(), nullable=False),
        sa.Column("budget_hours", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="USD"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_rate_history_role_name", "rate_history", ["role_name"], unique=False)

    op.create_table(
        "time_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_order_id", sa.String(length=36), sa.ForeignKey("work_orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("hours", sa.Float(), nullable=False),
        sa.Column("hourly_rate_snapshot", sa.Float(), nullable=True),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_time_logs_project_id", "time_logs", ["project_id"], unique=False)
    op.create_index("ix_time_logs_work_order_id", "time_logs", ["work_order_id"], unique=False)
    op.create_index("ix_time_logs_user_id", "time_logs", ["user_id"], unique=False)

    # Collaboration & workspace board tables
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("owner_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "boards",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "groups",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("board_id", sa.String(length=36), sa.ForeignKey("boards.id"), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("color_hex", sa.String(length=7), nullable=False, server_default="#6366f1"),
        sa.Column("position", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("group_id", sa.String(length=36), sa.ForeignKey("groups.id"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("position", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "column_values",
        sa.Column("item_id", sa.String(length=36), sa.ForeignKey("items.id"), primary_key=True),
        sa.Column("column_id", sa.String(length=100), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
    )

    op.create_table(
        "channels",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("type", CHANNEL_TYPE_ENUM, nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("channel_id", sa.String(length=36), sa.ForeignKey("channels.id", ondelete="CASCADE"), nullable=True),
        sa.Column("item_id", sa.String(length=36), sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=True),
        sa.Column("sender_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("channels")
    op.drop_table("column_values")
    op.drop_table("items")
    op.drop_table("groups")
    op.drop_table("boards")
    op.drop_table("workspaces")

    op.drop_index("ix_time_logs_user_id", table_name="time_logs")
    op.drop_index("ix_time_logs_work_order_id", table_name="time_logs")
    op.drop_index("ix_time_logs_project_id", table_name="time_logs")
    op.drop_table("time_logs")

    op.drop_index("ix_rate_history_role_name", table_name="rate_history")
    op.drop_table("rate_history")

    op.drop_index("ix_drawing_revisions_drawing_id", table_name="drawing_revisions")
    op.drop_table("drawing_revisions")

    op.drop_index("ix_drawings_status", table_name="drawings")
    op.drop_index("ix_drawings_work_order_id", table_name="drawings")
    op.drop_index("ix_drawings_project_id", table_name="drawings")
    op.drop_table("drawings")

    op.drop_index("ix_work_orders_stage", table_name="work_orders")
    op.drop_index("ix_work_orders_wo_number", table_name="work_orders")
    op.drop_index("ix_work_orders_project_id", table_name="work_orders")
    op.drop_table("work_orders")

    op.drop_index("ix_document_versions_upload_status", table_name="document_versions")
    op.drop_index("ix_document_versions_document_id", table_name="document_versions")
    op.drop_table("document_versions")

    op.drop_index("ix_documents_category", table_name="documents")
    op.drop_index("ix_documents_project_id", table_name="documents")
    op.drop_table("documents")

    op.drop_index("ix_oauth_tokens_provider", table_name="oauth_tokens")
    op.drop_table("oauth_tokens")

    op.drop_index("ix_audit_entity", table_name="audit_events")
    op.drop_index("ix_audit_events_created_at", table_name="audit_events")
    op.drop_index("ix_audit_events_project_id", table_name="audit_events")
    op.drop_index("ix_audit_events_action", table_name="audit_events")
    op.drop_index("ix_audit_events_actor_id", table_name="audit_events")
    op.drop_table("audit_events")

    op.drop_index("ix_project_client_shares_customer_id", table_name="project_client_shares")
    op.drop_index("ix_project_client_shares_project_id", table_name="project_client_shares")
    op.drop_table("project_client_shares")

    op.drop_index("ix_project_members_user_id", table_name="project_members")
    op.drop_index("ix_project_members_project_id", table_name="project_members")
    op.drop_table("project_members")

    op.drop_index("ix_projects_status_due", table_name="projects")
    op.drop_index("ix_projects_manager_id", table_name="projects")
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_index("ix_projects_customer_id", table_name="projects")
    op.drop_index("ix_projects_project_number", table_name="projects")
    op.drop_table("projects")

    op.drop_index("ix_customer_users_user_id", table_name="customer_users")
    op.drop_index("ix_customer_users_customer_id", table_name="customer_users")
    op.drop_table("customer_users")

    op.drop_index("ix_customers_email", table_name="customers")
    op.drop_index("ix_customers_customer_code", table_name="customers")
    op.drop_index("ix_customers_name", table_name="customers")
    op.drop_table("customers")

    op.drop_table("user_roles")
    op.drop_table("role_permissions")

    op.drop_index("ix_permissions_code", table_name="permissions")
    op.drop_table("permissions")

    op.drop_index("ix_roles_name", table_name="roles")
    op.drop_table("roles")

    op.drop_index("ix_users_phone", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for enum_type in (
            CHANNEL_TYPE_ENUM,
            UPLOAD_STATUS_ENUM,
            PROJECT_ROLE_ENUM,
            PROJECT_PRIORITY_ENUM,
            PROJECT_STATUS_ENUM,
            USER_ROLE_ENUM,
        ):
            enum_type.drop(bind, checkfirst=True)
