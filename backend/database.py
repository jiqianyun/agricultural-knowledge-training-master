"""
PostgreSQL 异步数据库连接（工业级重构版）
=========================================
重构要点：
  1. create_async_engine 增加 pool_pre_ping / pool_timeout / pool_recycle
  2. get_db 改为显式事务管理，失败时自动 rollback
  3. 新增 transactional_db 依赖——自动 commit/rollback 的事务上下文
  4. 连接池参数从 config 读取
"""
import logging
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
)
from sqlalchemy.orm import DeclarativeBase

from backend.config import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(
    settings.pg_dsn,
    echo=False,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_pre_ping=True,    # 自动检测断开的连接并回收
    pool_recycle=1800,      # 30 分钟回收连接，避免长连接失效
)

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db():
    """
    FastAPI 依赖注入：获取数据库会话。
    注意：此依赖不自动 commit，需要路由层显式调用 db.commit()。
    """
    async with async_session() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def transactional_session():
    """
    独立事务上下文管理器（非 FastAPI 依赖注入场景使用）。
    用于后台任务、Agent 回调等需要独立事务的场景。
    自动 commit，异常时自动 rollback。
    """
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db():
    """初始化数据库表（包括新增的聊天记录表和题目表）"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("数据库表初始化完成")
