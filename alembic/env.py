from __future__ import annotations

from logging.config import fileConfig
import importlib

from sqlalchemy import engine_from_config, pool

from backend.config import settings
from backend.database import Base

# 导入模型，确保 Base.metadata 包含所有表。
import backend.models  # noqa: F401

context = importlib.import_module("alembic.context")

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 使用项目配置中的同步 DSN，避免在 ini 中维护两份配置。
config.set_main_option("sqlalchemy.url", settings.pg_dsn_sync)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式迁移（生成 SQL，不直接连接数据库）。"""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式迁移（直接执行到数据库）。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()


