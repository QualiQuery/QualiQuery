"""查询结果缓存。

资质以年为单位变化，重复查询没有必要每次都过验证码。缓存键包含
``source_id + 归一化输入 + 参数摘要``，TTL 用适配器自己声明的 ``ttl_days``。

存储的是**适配器产出的记录**（draft 形态），不是上游原始结构——
这样缓存命中时也能走同一套渲染路径。
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select

from qualiquery.core.db import session_scope
from qualiquery.core.models import QueryCache


def make_key(source_id: str, value: str, params: dict[str, Any] | None = None) -> str:
    payload = repr(sorted((params or {}).items()))
    return hashlib.sha256(f"{source_id}|{value}|{payload}".encode()).hexdigest()[:40]


async def get(key: str, ttl_days: int) -> dict[str, Any] | None:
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
        payload["_cached_at"] = created.isoformat()
        return payload


async def put(key: str, source_id: str, payload: dict[str, Any]) -> None:
    async with session_scope() as session:
        entry = await session.get(QueryCache, key)
        if entry is None:
            session.add(QueryCache(key=key, source_id=source_id, payload=payload))
        else:
            entry.payload = payload
            entry.created_at = datetime.now(UTC)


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

