"""Add Learning Center tables (learning_courses, employee_enrollments).

Revision ID: 0012_learning_center
Revises: 0011_employee_experience
Create Date: 2026-11-25 12:28:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0012_learning_center"
down_revision = "0011_employee_experience"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learning_courses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("video_url", sa.String(length=512), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False, server_default="Millwork Engineering"),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("thumbnail_label", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_learning_courses_category", "learning_courses", ["category"], unique=False)

    op.create_table(
        "employee_enrollments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("work_order_id", sa.String(length=36), nullable=True),
        sa.Column("assigned_by", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="In Progress"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["course_id"], ["learning_courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_employee_enrollments_user_id", "employee_enrollments", ["user_id"], unique=False)
    op.create_index("ix_employee_enrollments_course_id", "employee_enrollments", ["course_id"], unique=False)
    op.create_index("ix_employee_enrollments_work_order_id", "employee_enrollments", ["work_order_id"], unique=False)
    op.create_index("ix_employee_enrollments_status", "employee_enrollments", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_employee_enrollments_status", table_name="employee_enrollments")
    op.drop_index("ix_employee_enrollments_work_order_id", table_name="employee_enrollments")
    op.drop_index("ix_employee_enrollments_course_id", table_name="employee_enrollments")
    op.drop_index("ix_employee_enrollments_user_id", table_name="employee_enrollments")
    op.drop_table("employee_enrollments")

    op.drop_index("ix_learning_courses_category", table_name="learning_courses")
    op.drop_table("learning_courses")
