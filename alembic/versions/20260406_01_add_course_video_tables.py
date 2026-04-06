"""add course and course_video tables

Revision ID: 20260406_01
Revises: 20260315_01
Create Date: 2026-04-06 15:30:00
"""
from __future__ import annotations

import importlib
import sqlalchemy as sa

op = importlib.import_module("alembic.op")


# revision identifiers, used by Alembic.
revision = "20260406_01"
down_revision = "20260315_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "course",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=50), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("created_at", sa.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["created_by"], ["farmer_basic.farmer_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_course_title", "course", ["title"], unique=False)
    op.create_index("ix_course_category", "course", ["category"], unique=False)

    op.create_table(
        "course_video",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_path", sa.String(length=500), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False, server_default="video/mp4"),
        sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("created_at", sa.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.TIMESTAMP(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["course_id"], ["course.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_course_video_course_id", "course_video", ["course_id"], unique=False)
    op.create_index("ix_course_video_course_sort", "course_video", ["course_id", "sort_order"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_course_video_course_sort", table_name="course_video")
    op.drop_index("ix_course_video_course_id", table_name="course_video")
    op.drop_table("course_video")

    op.drop_index("ix_course_category", table_name="course")
    op.drop_index("ix_course_title", table_name="course")
    op.drop_table("course")

