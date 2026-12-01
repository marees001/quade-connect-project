"""Add calendar_connections, calendar_event_links, calendar_oauth_states, and users.timezone."""

from alembic import op
import sqlalchemy as sa


revision = "0018_calendar_plugins"
down_revision = "0017_phase1_multitenancy_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"))

    op.create_table(
        "calendar_connections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("encrypted_refresh_token", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(), nullable=True),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("include_project_name", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("include_client_name", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("connected_at", sa.DateTime(), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("token_expired", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("user_id", "provider", name="uq_calendar_user_provider"),
    )

    op.create_table(
        "calendar_event_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "connection_id",
            sa.String(36),
            sa.ForeignKey("calendar_connections.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_id", sa.String(36), nullable=False, index=True),
        sa.Column("external_event_id", sa.String(255), nullable=False),
        sa.Column("last_pushed_at", sa.DateTime(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.UniqueConstraint("connection_id", "entity_type", "entity_id", name="uq_calendar_event_dedupe"),
    )

    op.create_table(
        "calendar_oauth_states",
        sa.Column("state", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("calendar_oauth_states")
    op.drop_table("calendar_event_links")
    op.drop_table("calendar_connections")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("timezone")
