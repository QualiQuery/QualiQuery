"""查询结果缓存。

资质以年为单位变化，重复查询没有必要每次都过验证码。缓存键包含
``source_id + 输入类型 + 归一化输入 + 参数摘要``，TTL 用适配器自己声明的 ``ttl_days``。

存储的是**适配器产出的记录**（draft 形态），不是上游原始结构——
这样缓存命中时也能走同一套渲染路径。
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.sqlite import insert

from qualiquery.core.db import session_scope
from qualiquery.core.models import QueryCache
from qualiquery.core.normalize import TargetKind, parse_target


def make_key(
    source_id: str, value: str, params: dict[str, Any] | None = None, *, kind: TargetKind | None = None,
) -> str:
    # 每个归一化值只有一种默认解释能沿用旧键。主动指定另一种输入类型时单独缓存，
    # 作业、速查和聚合均使用解析后的同一类型，不区分类型是自动识别还是用户传入。
    payload = repr(sorted((params or {}).items()))
    if kind and (not value or kind != parse_target(value).kind):
        payload = f"{kind}|{payload}"
    return hashlib.sha256(f"{source_id}|{value}|{payload}".encode()).hexdigest()[:40]


async def get(key: str, ttl_days: int, *, kind: TargetKind | None = None) -> dict[str, Any] | None:
    async with session_scope() as session:
        entry = await session.get(QueryCache, key)
        if entry is None:
            return None
        created = entry.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        if created < datetime.now(UTC) - timedelta(days=max(1, ttl_days)):
            return None
        payload = entry.payload or {}
        if kind and payload.get("kind") not in (kind, None):
            return None
        payload["_cached_at"] = created.isoformat()
        return payload


async def put(key: str, source_id: str, payload: dict[str, Any]) -> None:
    async with session_scope() as session:
        fields = {"payload": payload, "created_at": datetime.now(UTC)}
        statement = insert(QueryCache).values(key=key, source_id=source_id, **fields)
        await session.execute(statement.on_conflict_do_update(index_elements=[QueryCache.key], set_=fields))


async def discard(key: str) -> None:
    """一次强制刷新成功但无记录时，仅移除这次查询对应的旧记录。"""
    async with session_scope() as session:
        await session.execute(delete(QueryCache).where(QueryCache.key == key))


async def invalidate(source_id: str | None = None) -> int:
    async with session_scope() as session:
        stmt = delete(QueryCache)
        if source_id:
            stmt = stmt.where(QueryCache.source_id == source_id)
        result = await session.execute(stmt)
        return result.rowcount or 0


async def cleanup_expired() -> int:
    """Delete expired entries instead of waiting for every key to be read."""
    from qualiquery.adapters.registry import get_adapter
    now = datetime.now(UTC)
    async with session_scope() as session:
        rows = (await session.scalars(select(QueryCache))).all()
        expired: list[str] = []
        for row in rows:
            created = row.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            adapter = get_adapter(row.source_id)
            ttl_days = getattr(adapter, "ttl_days", 30) if adapter else 30
            if created < now - timedelta(days=max(1, ttl_days)):
                expired.append(row.key)
        if expired:
            await session.execute(delete(QueryCache).where(QueryCache.key.in_(expired)))
        return len(expired)


async def stats() -> dict[str, Any]:
    async with session_scope() as session:
        entries = int((await session.scalar(select(func.count(QueryCache.key)))) or 0)
        sources = (await session.scalars(select(QueryCache.source_id).distinct())).all()
    return {"entries": entries, "sources": sorted(sources)}

