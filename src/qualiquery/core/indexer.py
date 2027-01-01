"""索引层：把 INDEX 型源的 ``refresh`` 结果落到 ``index_entries``，并提供本地检索。

为什么要有这一层（DESIGN §3.2）：批次名单一次几百条、永久不变，但一次全量要扫几十个
公告页。落库之后，查询就是本地 SQL —— 0 秒、0 验证码、还能做「历史上批过没有」这种
只靠批次数据才回答得了的问题。
"""

from __future__ import annotations

import logging
import uuid
from contextlib import aclosing
from copy import copy
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, text

from qualiquery.adapters.base import LicenseDraft, LookupContext
from qualiquery.adapters.registry import get_adapter
from qualiquery.core.db import session_scope
from qualiquery.core.models import IndexCursor, IndexEntry, utcnow
from qualiquery.core.normalize import Target, TargetKind, normalize_license_no, normalize_name, parse_target
from qualiquery.core.timeutil import as_utc, iso, observation_time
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

    # 注册表返回共享实例，进度必须只属于本次刷新。
    adapter = copy(adapter)
    if max_items is not None and max_items <= 0:
        raise ValueError("max_items 必须大于 0")
    params: dict[str, Any] = {}
    if start is not None:
        params["start"] = start
    if scan is not None:
        params["scan"] = scan
    if extra_params:
        params.update(extra_params)

    async with session_scope() as session:
        row = await session.get(IndexCursor, source_id)
        previous = (row.cursor, row.updated_at) if row else None
    # 广电旧游标指向未读完的通告，但适配器从下一篇开始。重读以免跳过剩余行。
    cursor = previous[0] if previous and not full and source_id != "nrta_radio_tv" else None

    transport = await make_transport()
    inserted = 0
    limited = False
    changes = {"updated": 0, "skipped": 0}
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
        async with aclosing(adapter.refresh(cursor, ctx)) as stream:
            async for draft in stream:
                buffer.append(draft)
                seen += 1
                if max_items and seen >= max_items:
                    limited = True
                    break
                if len(buffer) >= 200:
                    inserted += await _flush(source_id, buffer, batches, changes)
                    buffer.clear()
        if buffer:
            inserted += await _flush(source_id, buffer, batches, changes)
    finally:
        await transport.aclose()

    failed = list(getattr(adapter, "failed_notices", ()))
    progress = getattr(adapter, "progress", None)
    # 海关游标是可重读的页号。其他源被截断后不能把当前批次当成已完成。
    partial = limited or bool(failed) or (source_id in {"customs_credit", "nrta_radio_tv"} and bool(progress))
    save_progress = not partial or (source_id == "customs_credit" and bool(progress))
    async with session_scope() as session:
        await session.execute(text("BEGIN IMMEDIATE"))
        row = await session.get(IndexCursor, source_id)
        new_cursor = row.cursor if row else None
        # 同时运行的另一轮刷新已提交时，不用本轮过期进度回写。
        changed = previous != ((row.cursor, row.updated_at) if row else None)
        if save_progress and not changed:
            new_cursor = str(progress) if progress else None
            if new_cursor is None:
                if row:
                    await session.delete(row)
            elif row is None:
                session.add(IndexCursor(source_id=source_id, cursor=new_cursor))
            else:
                row.cursor = new_cursor
                row.updated_at = utcnow()

    stats = {
        "source_id": source_id,
        "scanned": seen,
        "inserted": inserted,
        **changes,
        "partial": partial,
        "failed_notices": failed,
        "cursor": new_cursor,
        "from_cursor": cursor,
        "batches": sorted(batches),
    }
    log.info("索引刷新完成：%s", stats)
    return stats


def _snapshot_date(payload: dict[str, Any], issued: str | None) -> datetime | None:
    # 名录截止日优先于发布日期。两者都不能当作实际发证日返回。
    for value in (payload.get("as_of"), issued, payload.get("published_at")):
        stamp = observation_time(value)
        if stamp:
            return stamp
    return None


def _older(existing: IndexEntry, draft: LicenseDraft) -> bool:
    payload = draft.payload or {}
    previous = _snapshot_date(existing.payload or {}, existing.record_date)
    current = _snapshot_date(payload, draft.issued_at)
    if previous:
        return current is None or current < previous
    if existing.source_id == "vatsc_batch":
        old = (existing.batch or "").removeprefix("notice:")
        new = str(payload.get("batch") or "").removeprefix("notice:")
        if old.isdecimal() and new.isdecimal():
            return int(new) < int(old)
    return False


async def _flush(
    source_id: str, drafts: list[LicenseDraft], batches: set[str], changes: dict[str, int] | None = None,
) -> int:
    """同一条快照的主体、状态与原始证据必须一起更新。"""
    if not drafts:
        return 0
    count = updated = skipped = 0
    async with session_scope() as session:
        # 读后写需要在同一个 SQLite 写事务中完成，否则并发刷新可能同时判断为新增。
        await session.execute(text("BEGIN IMMEDIATE"))
        for draft in drafts:
            scope = draft.scope or ""
            payload = draft.payload or {}
            uscc = str(payload.get("uscc") or payload.get("socialCreditCode") or "").strip().upper() or None
            batch = str(payload.get("batch") or "") or None
            if batch:
                batches.add(batch)
            raw = (draft.license_no_raw or "").strip()
            entity_key = uscc or normalize_name(scope) or scope.strip()
            if not raw and not entity_key:
                skipped += 1
                continue
            query = select(IndexEntry).where(
                IndexEntry.source_id == source_id, IndexEntry.category == draft.category,
            )
            if raw:
                query = query.where(IndexEntry.license_no_raw == raw, IndexEntry.license_no_raw != "")
            else:
                query = query.where(IndexEntry.license_no_raw == "", IndexEntry.entity_key == entity_key)
            existing = await session.scalar(query)
            if existing is not None:
                # 发放名单不能证明恢复有效。旧公告也不能改写主体或给已有记录续时。
                if (existing.status == "revoked" and draft.status != "revoked") or _older(existing, draft):
                    skipped += 1
                    continue
                entry = existing
                updated += 1
            else:
                entry = IndexEntry(id=_new_id(), source_id=source_id, category=str(draft.category))
                session.add(entry)
                count += 1
            entry.entity_name = scope
            entry.entity_name_norm = normalize_name(scope)
            entry.entity_key = entity_key
            entry.uscc = uscc
            entry.license_no_raw = raw
            entry.license_no_normalized = draft.license_no_normalized
            entry.batch = batch
            entry.record_date = draft.issued_at
            entry.status = str(draft.status or "unknown")
            entry.payload = draft.payload
            entry.updated_at = utcnow()
    if changes is not None:
        changes["updated"] += updated
        changes["skipped"] += skipped
    return count


async def lookup_index(
    source_id: str, value: str, *, limit: int = 20, offset: int = 0,
    pagination: dict[str, Any] | None = None, categories: set[str] | None = None, kind: str | None = None,
) -> list[dict[str, Any]]:
    """优先按统一社会信用代码或证号、名称等值查询，名称无精确结果再模糊查询。"""
    norm = normalize_name(value)
    if not norm:
        return []
    target = parse_target(value, kind)
    async with session_scope() as session:
        base = select(IndexEntry).where(IndexEntry.source_id == source_id)
        # 海关信用和报关备案同库。先限定类别，精确命中、模糊回退和总数才能对应同一口径。
        if categories:
            base = base.where(IndexEntry.category.in_(categories))
        if target.kind == TargetKind.USCC:
            # 兼容尚未刷新的旧索引，它们的信用代码只存在原始字段中。
            code = target.normalized
            query = base.where(or_(
                IndexEntry.uscc == code,
                IndexEntry.license_no_normalized == code,
                IndexEntry.uscc.is_(None) & (
                    (func.upper(func.trim(IndexEntry.payload["uscc"].as_string())) == code)
                    | (func.upper(func.trim(IndexEntry.payload["socialCreditCode"].as_string())) == code)
                ),
            ))
        elif kind == TargetKind.LICENSE_NO:
            query = base.where(IndexEntry.license_no_normalized == target.normalized, IndexEntry.license_no_normalized != "")
        else:
            match = IndexEntry.entity_name_norm == norm
            if not kind and (number := normalize_license_no(value)):
                match = or_(match, IndexEntry.license_no_normalized == number)
            query = base.where(match)
            if not await session.scalar(query.with_only_columns(IndexEntry.id).limit(1)):
                query = base.where(IndexEntry.entity_name_norm.contains(norm, autoescape=True))
        query = query.order_by(IndexEntry.license_no_raw, IndexEntry.category, IndexEntry.id)
        rows = (await session.scalars(query.offset(offset).limit(limit + 1))).all()
        if pagination is not None:
            if len(rows) > limit or offset:
                total = await session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
            else:
                total = len(rows)
            pagination.update(returned=min(len(rows), limit), total=total, truncated=total > min(len(rows), limit))
        rows = rows[:limit]
    adapter = get_adapter(source_id)
    cutoff = utcnow() - timedelta(days=max(1, adapter.ttl_days)) if adapter else None
    return [
        {
            "id": r.id,
            "category": r.category,
            "license_no": r.license_no_raw,
            "license_no_normalized": r.license_no_normalized,
            "scope": r.entity_name,
            # 历史名录只能说明曾经命中，有明确注销公告时才给出状态。
            "status": "revoked" if r.status == "revoked" else "unknown",
            "status_basis": "source" if r.status == "revoked" else "hit",
            "uscc": r.uscc or (r.payload or {}).get("uscc") or (r.payload or {}).get("socialCreditCode"),
            "issued_at": r.record_date,
            "expires_at": None,
            "authority": None,
            "source_id": r.source_id,
            "observed_at": iso(r.updated_at),
            "snapshot_as_of": r.payload["as_of"] if isinstance((r.payload or {}).get("as_of"), str) else None,
            "stale": bool(cutoff and as_utc(r.updated_at) < cutoff),
            "confidence": 0.9,
            "cached": True,
            "payload": r.payload,
        }
        for r in rows
    ]


async def clear_index(source_id: str | None = None) -> int:
    async with session_scope() as session:
        stmt = delete(IndexEntry)
        cursors = delete(IndexCursor)
        if source_id:
            stmt = stmt.where(IndexEntry.source_id == source_id)
            cursors = cursors.where(IndexCursor.source_id == source_id)
        await session.execute(cursors)
        result = await session.execute(stmt)
        return result.rowcount or 0


async def index_stats(*, categories: set[str] | None = None) -> dict[str, Any]:
    """按源统计条数。

    早先是把整张表 ORM 加载进内存再数——60,483 行时实测 **1.6s** 且吃掉几十 MB；
    改成 `GROUP BY` 由 SQLite 直接算，个位数毫秒。
    """
    async with session_scope() as session:
        query = select(IndexEntry.source_id, func.count()).group_by(IndexEntry.source_id)
        if categories:
            query = query.where(IndexEntry.category.in_(categories))
        rows = (await session.execute(query)).all()
    by_source = {str(source): int(count) for source, count in rows}
    return {"entries": sum(by_source.values()), "by_source": by_source}
