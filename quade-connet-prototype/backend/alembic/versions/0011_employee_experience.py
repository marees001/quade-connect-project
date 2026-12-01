"""Add Employee Experience tables (employee_questions, question_messages, employee_achievements).

Revision ID: 0011_employee_experience
Revises: 0010_qc_101_checklist
Create Date: 2026-11-25 10:20:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0011_employee_experience"
down_revision = "0010_qc_101_checklist"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employee_questions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("work_order_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="Open"),
        sa.Column("is_blocking", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_employee_questions_user_id", "employee_questions", ["user_id"], unique=False)
    op.create_index("ix_employee_questions_project_id", "employee_questions", ["project_id"], unique=False)
    op.create_index("ix_employee_questions_work_order_id", "employee_questions", ["work_order_id"], unique=False)
    op.create_index("ix_employee_questions_status", "employee_questions", ["status"], unique=False)

    op.create_table(
        "question_messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("question_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("attachment_url", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["question_id"], ["employee_questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_question_messages_question_id", "question_messages", ["question_id"], unique=False)
    op.create_index("ix_question_messages_user_id", "question_messages", ["user_id"], unique=False)

    op.create_table(
        "employee_achievements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("achievement_type", sa.String(length=100), nullable=False),
        sa.Column("awarded_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_employee_achievements_user_id", "employee_achievements", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_employee_achievements_user_id", table_name="employee_achievements")
    op.drop_table("employee_achievements")

    op.drop_index("ix_question_messages_user_id", table_name="question_messages")
    op.drop_index("ix_question_messages_question_id", table_name="question_messages")
    op.drop_table("question_messages")

    op.drop_index("ix_employee_questions_status", table_name="employee_questions")
    op.drop_index("ix_employee_questions_work_order_id", table_name="employee_questions")
    op.drop_index("ix_employee_questions_project_id", table_name="employee_questions")
    op.drop_index("ix_employee_questions_user_id", table_name="employee_questions")
    op.drop_table("employee_questions")
