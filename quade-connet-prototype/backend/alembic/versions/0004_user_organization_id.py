"""Add organization_id column to users for Stage 6 team assignment & admin user management

Revision ID: 0004_user_organization_id
Revises: 0003_workflow_state_machine
Create Date: 2026-11-19
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0004_user_organization_id"
down_revision: Union[str, None] = "0003_workflow_state_machine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("organization_id", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_users_organization_id", ["organization_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_organization_id")
        batch_op.drop_column("organization_id")
