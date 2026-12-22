"""索引层：把 INDEX 型源的 ``refresh`` 结果落到 ``index_entries``，并提供本地检索。

为什么要有这一层（DESIGN §3.2）：批次名单一次几百条、永久不变，但一次全量要扫几十个
公告页。落库之后，查询就是本地 SQL —— 0 秒、0 验证码、还能做「历史上批过没有」这种
只靠批次数据才回答得了的问题。
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import delete, func, or_, select

from qualiquery.adapters.base import LicenseDraft, LookupContext
from qualiquery.adapters.registry import get_adapter
from qualiquery.core.db import session_scope
from qualiquery.core.models import IndexCursor, IndexEntry, utcnow
from qualiquery.core.normalize import Target, TargetKind, normalize_name
from qualiquery.net.factory import make_transport

log = logging.getLogger("qualiquery.indexer")


def _new_id() -> str:
    return f"x_{uuid.uuid4().hex[:16]}"


async def refresh_source(
    source_id: str,
    *,
    start: int | None = None,
    scan: int | None = None,
    max_items: int | None = None,
    full: bool = False,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """跑一次 INDEX 型源的 refresh，落库并返回统计。"""
    adapter = get_adapter(source_id)
    if adapter is None:
        raise ValueError(f"未注册的数据源：{source_id}")

    params: dict[str, Any] = {}
    if start is not None:
        params["start"] = start
    if scan is not None:
        params["scan"] = scan
    if extra_params:
        params.update(extra_params)

    # 水位线：无 --full 时读上次进度，只处理新增
    cursor: str | None = None
    if not full:
        async with session_scope() as session:
            row = await session.get(IndexCursor, source_id)
            cursor = row.cursor if row and row.cursor else None

    transport = await make_transport()
    inserted = 0
    seen = 0
    batches: set[str] = set()
    try:
        ctx = LookupContext(
            target=Target(TargetKind.ENTITY_NAME, source_id, source_id),
            transport=transport,
            params=params,
            logger=logging.getLogger(f"qualiquery.indexer.{source_id}"),
        )
        buffer: list[LicenseDraft] = []
        async for draft in adapter.refresh(cursor, ctx):
            buffer.append(draft)
            seen += 1
            if max_items and seen >= max_items:
                break
            if len(buffer) >= 200:
                inserted += await _flush(source_id, buffer, batches)
                buffer.clear()
        if buffer:
            inserted += await _flush(source_id, buffer, batches)
    finally:
        await transport.aclose()

    new_cursor = getattr(adapter, "progress", None)
    if new_cursor:
        async with session_scope() as session:
            row = await session.get(IndexCursor, source_id)
            if row is None:
                session.add(IndexCursor(source_id=source_id, cursor=str(new_cursor)))
            else:
                row.cursor = str(new_cursor)
                row.updated_at = utcnow()

    stats = {
        "source_id": source_id,
        "scanned": seen,
        "inserted": inserted,
        "cursor": new_cursor,
        "from_cursor": cursor,
        "batches": sorted(batches),
    }
    log.info("索引刷新完成：%s", stats)
    return stats


async def _flush(source_id: str, drafts: list[LicenseDraft], batches: set[str]) -> int:
    """写入索引。按 (source_id, license_no_raw) 唯一约束去重。"""
    if not drafts:
        return 0
    count = 0
    async with session_scope() as session:
        for draft in drafts:
            scope = draft.scope or ""
            payload = draft.payload or {}
            batch = str(payload.get("batch") or "") or None
            if batch:
                batches.add(batch)
            existing = await session.scalar(
                select(IndexEntry).where(
                    IndexEntry.source_id == source_id,
                    IndexEntry.license_no_raw == draft.license_no_raw,
                )
            )
            if existing is not None:
                existing.updated_at = utcnow()
                continue
            session.add(
                IndexEntry(
                    id=_new_id(),
                    source_id=source_id,
                    category=str(draft.category),
                    entity_name=scope,
                    entity_name_norm=normalize_name(scope),
                    entity_key=normalize_name(scope) or scope,
                    uscc=None,
                    license_no_raw=draft.license_no_raw,
                    license_no_normalized=draft.license_no_normalized,
                    batch=batch,
                    record_date=draft.issued_at,
                    status=str(draft.status),
                    payload=draft.payload,
                )
            )
            count += 1
    return count


async def lookup_index(source_id: str, value: str, *, limit: int = 20) -> list[dict[str, Any]]:
    """在本地索引里按「许可证号 或 公司名」检索。

    两段式：先走**等值匹配**（`license_no_normalized` / `entity_name_norm` 都有索引，
    命中就是毫秒级），没命中才退到 `contains` 做模糊匹配。

    原因：`LIKE '%x%'` 用不上索引，会扫全表——57,392 行时实测 ~110ms，
    而且**每次**查询都要付这个代价（因为它在同一个 OR 里）。拆开之后精确查询回到 ~2ms。
    """
    norm = normalize_name(value)
    if not norm:
        return []
    async with session_scope() as session:
        base = select(IndexEntry).where(IndexEntry.source_id == source_id)
        rows = (
            await session.scalars(
                base.where(
                    or_(
                        IndexEntry.license_no_normalized == norm,
                        IndexEntry.entity_name_norm == norm,
                    )
                ).limit(limit)
            )
        ).all()
        if not rows:
            rows = (
                await session.scalars(
                    base.where(IndexEntry.entity_name_norm.contains(norm)).limit(limit)
                )
            ).all()
    return [
        {
            "id": r.id,
            "category": r.category,
            "license_no": r.license_no_raw,
            "license_no_normalized": r.license_no_normalized,
            "scope": r.entity_name,
            "status": r.status,
            "issued_at": r.record_date,
            "expires_at": None,
            "authority": None,
            "source_id": r.source_id,
            "observed_at": r.updated_at.isoformat() if r.updated_at else None,
            "confidence": 0.9,
            "cached": True,
            "payload": r.payload,
        }
        for r in rows
    ]


async def clear_index(source_id: str | None = None) -> int:
    async with session_scope() as session:
        stmt = delete(IndexEntry)
        if source_id:
            stmt = stmt.where(IndexEntry.source_id == source_id)
        result = await session.execute(stmt)
        return result.rowcount or 0


async def index_stats() -> dict[str, Any]:
    """按源统计条数。

    早先是把整张表 ORM 加载进内存再数——60,483 行时实测 **1.6s** 且吃掉几十 MB；
    改成 `GROUP BY` 由 SQLite 直接算，个位数毫秒。
    """
    async with session_scope() as session:
        rows = (
            await session.execute(
                select(IndexEntry.source_id, func.count()).group_by(IndexEntry.source_id)
            )
        ).all()
    by_source = {str(source): int(count) for source, count in rows}
    return {"entries": sum(by_source.values()), "by_source": by_source}
