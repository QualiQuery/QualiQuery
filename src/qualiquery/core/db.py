"""SQLite 持久化：异步引擎 + 会话工厂 + 便捷查询。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import Connection, MetaData, delete, func, inspect, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

from qualiquery.core.config import config, store
from qualiquery.core.models import Base, IndexEntry, QueryHistory


def _db_url() -> str:
    return f"sqlite+aiosqlite:///{(store.data_dir / 'qualiquery.db').as_posix()}"


engine: AsyncEngine = create_async_engine(_db_url(), echo=False, future=True)
SessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)


def _upgrade_index_keys(conn: Connection) -> None:
    """旧表的内联唯一约束无法单独删除。只重建已知的旧结构，保留原记录和用户索引。"""
    table = IndexEntry.__table__
    inspector = inspect(conn)
    constraints = inspector.get_unique_constraints(table.name)
    if not any(c["column_names"] == ["source_id", "license_no_raw"] for c in constraints):
        return
    if len(constraints) != 1 or {c["name"] for c in inspector.get_columns(table.name)} != set(table.columns.keys()):
        raise RuntimeError("本地索引表结构不匹配，已取消升级，原记录保持不变")
    definitions = conn.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE tbl_name='index_entries' AND type IN ('index','trigger') AND sql IS NOT NULL"
    ).scalars().all()
    replacement = table.to_metadata(MetaData(), name="index_entries_upgrade")
    conn.execute(CreateTable(replacement))
    conn.execute(replacement.insert().from_select(table.columns.keys(), select(table)))
    conn.exec_driver_sql("DROP TABLE index_entries")
    conn.exec_driver_sql("ALTER TABLE index_entries_upgrade RENAME TO index_entries")
    for ddl in definitions:
        conn.exec_driver_sql(ddl)
    for index in table.indexes:
        index.create(conn, checkfirst=True)


def _upgrade_sqlite(conn: Connection) -> None:
    """create_all 不会更新已有表。升级和数据复制在同一写事务中完成。"""
    _upgrade_index_keys(conn)
    columns = {c["name"] for c in inspect(conn).get_columns("license_records")}
    if "status_basis" not in columns:
        conn.exec_driver_sql("ALTER TABLE license_records ADD COLUMN status_basis VARCHAR(16) NOT NULL DEFAULT 'hit'")

    table_sql = conn.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='query_history'"
    ).scalar_one()
    if "AUTOINCREMENT" in table_sql.upper():
        return
    # SQLite 无法用 ALTER COLUMN 补 AUTOINCREMENT。只迁移已知格式，并重建原表索引和触发器。
    history = QueryHistory.__table__
    if {c["name"] for c in inspect(conn).get_columns("query_history")} != set(history.columns.keys()):
        raise RuntimeError("查询历史表结构与当前版本不匹配，已取消迁移，原有记录保持不变")
    definitions = conn.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE tbl_name='query_history' AND type IN ('index','trigger') AND sql IS NOT NULL"
    ).scalars().all()
    replacement = history.to_metadata(MetaData(), name="query_history_upgrade")
    conn.execute(CreateTable(replacement))
    conn.execute(replacement.insert().from_select(history.columns.keys(), select(history)))
    conn.exec_driver_sql("DROP TABLE query_history")
    conn.exec_driver_sql("ALTER TABLE query_history_upgrade RENAME TO query_history")
    for ddl in definitions:
        conn.exec_driver_sql(ddl)
    # 旧表无法推知已删除的最大 ID。升级时把序列移出早期短编号区间，已有链接和行号保持不变。
    conn.exec_driver_sql(
        "UPDATE sqlite_sequence SET seq = max(seq, CAST(strftime('%s','now') AS INTEGER)) WHERE name='query_history'"
    )


async def init_db() -> None:
    async with engine.begin() as conn:
        # sqlite3 在旧事务模式下不会为 DDL 自动开启事务。串行化桌面端和 MCP 的并发初始化。
        await conn.exec_driver_sql("BEGIN IMMEDIATE")
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_upgrade_sqlite)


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


async def add_history(session: AsyncSession, *, type_: str, keyword: str, count: int, payload: object) -> int | None:
    if not config.history.save_query_history or config.history.max_rows <= 0:
        return None
    row = QueryHistory(type=type_, keyword=keyword, result_count=count, payload=payload)
    session.add(row)
    await session.flush()
    total = (await session.scalar(select(func.count(QueryHistory.id)))) or 0
    if total > config.history.max_rows:
        overflow = total - config.history.max_rows
        stale = (
            await session.scalars(
                select(QueryHistory.id).order_by(QueryHistory.created_at.asc(), QueryHistory.id.asc()).limit(overflow)
            )
        ).all()
        if stale:
            await session.execute(delete(QueryHistory).where(QueryHistory.id.in_(stale)))
    return row.id
