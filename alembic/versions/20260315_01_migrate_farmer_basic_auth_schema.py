"""migrate farmer_basic to unified auth schema

Revision ID: 20260315_01
Revises:
Create Date: 2026-03-15 12:00:00
"""
from __future__ import annotations

import importlib
import sqlalchemy as sa

op = importlib.import_module("alembic.op")


# revision identifiers, used by Alembic.
revision = "20260315_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1) 新增认证相关字段（先允许 NULL，避免旧数据阻塞迁移）
    op.add_column("farmer_basic", sa.Column("username", sa.String(length=50), nullable=True))
    op.add_column("farmer_basic", sa.Column("phone", sa.String(length=20), nullable=True))
    op.add_column("farmer_basic", sa.Column("password_hash", sa.String(length=255), nullable=True))
    op.add_column("farmer_basic", sa.Column("role", sa.String(length=20), nullable=True))
    op.add_column("farmer_basic", sa.Column("is_deleted", sa.Boolean(), nullable=True))
    op.add_column("farmer_basic", sa.Column("profile_completed", sa.Boolean(), nullable=True))
    op.add_column(
        "farmer_basic",
        sa.Column("created_at", sa.TIMESTAMP(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.add_column(
        "farmer_basic",
        sa.Column("updated_at", sa.TIMESTAMP(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
    )

    # 2) 历史数据回填
    op.execute("UPDATE farmer_basic SET username = farmer_id WHERE username IS NULL")
    op.execute("UPDATE farmer_basic SET role = 'user' WHERE role IS NULL")
    op.execute("UPDATE farmer_basic SET is_deleted = FALSE WHERE is_deleted IS NULL")
    op.execute("UPDATE farmer_basic SET profile_completed = FALSE WHERE profile_completed IS NULL")
    op.execute("UPDATE farmer_basic SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
    op.execute("UPDATE farmer_basic SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL")

    # 3) 对普通用户按已填字段计算 profile_completed（管理员强制为 true）
    op.execute(
        """
        UPDATE farmer_basic
        SET profile_completed = CASE
            WHEN role = 'admin' THEN TRUE
            WHEN name IS NOT NULL
                 AND gender IS NOT NULL
                 AND age IS NOT NULL
                 AND region IS NOT NULL
                 AND education IS NOT NULL
            THEN TRUE
            ELSE FALSE
        END
        """
    )

    # 4) 列约束增强
    op.alter_column("farmer_basic", "username", existing_type=sa.String(length=50), nullable=False)
    op.alter_column("farmer_basic", "role", existing_type=sa.String(length=20), nullable=False)
    op.alter_column("farmer_basic", "is_deleted", existing_type=sa.Boolean(), nullable=False)
    op.alter_column("farmer_basic", "profile_completed", existing_type=sa.Boolean(), nullable=False)
    op.alter_column("farmer_basic", "created_at", existing_type=sa.TIMESTAMP(), nullable=False)
    op.alter_column("farmer_basic", "updated_at", existing_type=sa.TIMESTAMP(), nullable=False)

    # 5) 索引与唯一约束
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_farmer_basic_username ON farmer_basic (username)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_farmer_basic_phone ON farmer_basic (phone) WHERE phone IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_farmer_basic_username ON farmer_basic (username)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_farmer_basic_phone ON farmer_basic (phone)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_farmer_basic_name ON farmer_basic (name)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_farmer_basic_region ON farmer_basic (region)")


def downgrade() -> None:
    # 反向删除索引
    op.execute("DROP INDEX IF EXISTS ux_farmer_basic_username")
    op.execute("DROP INDEX IF EXISTS ux_farmer_basic_phone")
    op.execute("DROP INDEX IF EXISTS ix_farmer_basic_username")
    op.execute("DROP INDEX IF EXISTS ix_farmer_basic_phone")

    # name/region 索引可能为历史已存在，谨慎删除新增同名索引
    op.execute("DROP INDEX IF EXISTS ix_farmer_basic_name")
    op.execute("DROP INDEX IF EXISTS ix_farmer_basic_region")

    # 反向删除新增列
    op.drop_column("farmer_basic", "updated_at")
    op.drop_column("farmer_basic", "created_at")
    op.drop_column("farmer_basic", "profile_completed")
    op.drop_column("farmer_basic", "is_deleted")
    op.drop_column("farmer_basic", "role")
    op.drop_column("farmer_basic", "password_hash")
    op.drop_column("farmer_basic", "phone")
    op.drop_column("farmer_basic", "username")


