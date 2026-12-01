"""Add Phase 1 multi-tenancy organization_id columns/indexes and audit_events.ip_address.

Revision ID: 0017_phase1_multitenancy_audit
Revises: 0016_pgvector_phase0
Create Date: 2026-11-26 23:28:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0017_phase1_multitenancy_audit"
down_revision = "0016_pgvector_phase0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "projects" in tables:
        proj_cols = {c["name"] for c in inspector.get_columns("projects")}
        if "organization_id" not in proj_cols:
            op.add_column("projects", sa.Column("organization_id", sa.String(length=36), nullable=True))
        proj_indexes = {idx["name"] for idx in inspector.get_indexes("projects")}
        if "ix_projects_organization_id" not in proj_indexes:
            op.create_index("ix_projects_organization_id", "projects", ["organization_id"], unique=False)

    if "work_orders" in tables:
        wo_cols = {c["name"] for c in inspector.get_columns("work_orders")}
        if "organization_id" not in wo_cols:
            op.add_column("work_orders", sa.Column("organization_id", sa.String(length=36), nullable=True))
        wo_indexes = {idx["name"] for idx in inspector.get_indexes("work_orders")}
        if "ix_work_orders_organization_id" not in wo_indexes:
            op.create_index("ix_work_orders_organization_id", "work_orders", ["organization_id"], unique=False)

    if "time_logs" in tables:
        tl_cols = {c["name"] for c in inspector.get_columns("time_logs")}
        if "organization_id" not in tl_cols:
            op.add_column("time_logs", sa.Column("organization_id", sa.String(length=36), nullable=True))
        tl_indexes = {idx["name"] for idx in inspector.get_indexes("time_logs")}
        if "ix_time_logs_organization_id" not in tl_indexes:
            op.create_index("ix_time_logs_organization_id", "time_logs", ["organization_id"], unique=False)

    if "audit_events" in tables:
        audit_cols = {c["name"] for c in inspector.get_columns("audit_events")}
        if "ip_address" not in audit_cols:
            op.add_column("audit_events", sa.Column("ip_address", sa.String(length=64), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "audit_events" in tables:
        audit_cols = {c["name"] for c in inspector.get_columns("audit_events")}
        if "ip_address" in audit_cols:
            with op.batch_alter_table("audit_events") as batch_op:
                batch_op.drop_column("ip_address")

    if "time_logs" in tables:
        tl_indexes = {idx["name"] for idx in inspector.get_indexes("time_logs")}
        if "ix_time_logs_organization_id" in tl_indexes:
            op.drop_index("ix_time_logs_organization_id", table_name="time_logs")
        tl_cols = {c["name"] for c in inspector.get_columns("time_logs")}
        if "organization_id" in tl_cols:
            with op.batch_alter_table("time_logs") as batch_op:
                batch_op.drop_column("organization_id")

    if "work_orders" in tables:
        wo_indexes = {idx["name"] for idx in inspector.get_indexes("work_orders")}
        if "ix_work_orders_organization_id" in wo_indexes:
            op.drop_index("ix_work_orders_organization_id", table_name="work_orders")
        wo_cols = {c["name"] for c in inspector.get_columns("work_orders")}
        if "organization_id" in wo_cols:
            with op.batch_alter_table("work_orders") as batch_op:
                batch_op.drop_column("organization_id")

    if "projects" in tables:
        proj_indexes = {idx["name"] for idx in inspector.get_indexes("projects")}
        if "ix_projects_organization_id" in proj_indexes:
            op.drop_index("ix_projects_organization_id", table_name="projects")
