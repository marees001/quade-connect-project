"""Enable pgvector extension and add Vector(1024) column on ai_knowledge_chunks.

Revision ID: 0016_pgvector_phase0
Revises: 0015_client_portal_workflow
Create Date: 2026-11-26 22:05:00
"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision = "0016_pgvector_phase0"
down_revision = "0015_client_portal_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("ai_knowledge_chunks")}

    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        if "embedding_vector" not in cols:
            op.add_column("ai_knowledge_chunks", sa.Column("embedding_vector", Vector(1024), nullable=True))
    else:
        if "embedding_vector" not in cols:
            op.add_column("ai_knowledge_chunks", sa.Column("embedding_vector", sa.Text(), nullable=True))


def downgrade() -> None:
    # Keep the PostgreSQL `vector` extension intact because it may be shared across databases.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("ai_knowledge_chunks")}
    if "embedding_vector" in cols:
        with op.batch_alter_table("ai_knowledge_chunks") as batch_op:
            batch_op.drop_column("embedding_vector")
