"""SQLite 持久化：异步引擎 + 会话工厂 + 便捷查询。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from qualiquery.core.config import config, store
from qualiquery.core.models import Base, QueryHistory


def _db_url() -> str:
    return f"sqlite+aiosqlite:///{(store.data_dir / 'qualiquery.db').as_posix()}"


engine: AsyncEngine = create_async_engine(_db_url(), echo=False, future=True)
SessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose_db() -> None:
    await engine.dispose()


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖。"""
    async with SessionLocal() as session:
        yield session


# ---- 常用操作：把 SQL 留在 core，路由层保持薄 ----


async def add_history(session: AsyncSession, *, type_: str, keyword: str, count: int, payload: object) -> None:
    if not config.history.save_query_history:
        return
    session.add(QueryHistory(type=type_, keyword=keyword, result_count=count, payload=payload))
    await session.flush()
    total = (await session.scalar(select(func.count(QueryHistory.id)))) or 0
    if total > config.history.max_rows:
        overflow = total - config.history.max_rows
        stale = (
            await session.scalars(
                select(QueryHistory.id).order_by(QueryHistory.created_at.asc()).limit(overflow)
            )
        ).all()
        if stale:
            await session.execute(delete(QueryHistory).where(QueryHistory.id.in_(stale)))
