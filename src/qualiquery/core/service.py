"""查询服务层：HTTP 路由与 MCP 工具共用同一份实现。

抽出这层的直接原因：速查逻辑一开始只写在路由里，接 MCP 时就要复制一遍——
复制出来的第二份必然先腐化。现在 `quick_query` 是唯一 owner。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from qualiquery.adapters.base import Channel, LicenseDraft, LookupContext
from qualiquery.adapters.registry import get_adapter
from qualiquery.core import cache
from qualiquery.core.health import record_call
from qualiquery.core.indexer import index_stats, lookup_index
from qualiquery.core.institutions import find_source
from qualiquery.core.normalize import parse_target
from qualiquery.core.serializers import record_names
from qualiquery.core.timeutil import iso_now
from qualiquery.net.factory import make_transport
from qualiquery.net.transport import TransportError

log = logging.getLogger("qualiquery.service")


def _status(status: str | None, basis: str, expires_at: str | None) -> tuple[str, str]:
    """只采用显式状态字段或可解析的有效期，按中国标准时间判断到期日。"""
    if basis == "source" and status in {"revoked", "not_listed", "expired"}:
        return str(status), basis
    if expires_at:
        text = expires_at.strip().replace("/", "-").replace(".", "-")
        try:
            end = datetime.strptime(text.split("T")[0].split(" ")[0], "%Y-%m-%d").date()
        except ValueError:
            pass
        else:
            if end < datetime.now(timezone(timedelta(hours=8))).date():
                return "expired", "expiry"
            if basis != "source" or status != "valid":
                return "valid", "expiry"
    if basis == "source" and status == "valid":
        return "valid", basis
    return "unknown", "hit"


def _resolve_status(draft: LicenseDraft) -> tuple[str, str]:
    return _status(draft.status, draft.status_basis, draft.expires_at)


def cached_record(raw: dict[str, Any], source_id: str, cached_at: str | None) -> dict[str, Any]:
    """修正过去缓存中误标为源站核验的记录，每次读取都重新比较日期。"""
    item = dict(raw, cached=True, source_id=source_id)
    item["observed_at"] = item.get("observed_at") or cached_at
    for key, value in record_names(source_id, item.get("category"), item.get("payload")).items():
        item.setdefault(key, value)
    status = item.get("status")
    basis = item.get("status_basis") or "hit"
    if source_id in {"samr_food", "mct_culture", "vatsc", "mps_beian"}:
        basis = "hit"
    if source_id == "miit_icp":
        basis = "source" if status == "not_listed" else "hit"
    item["status"], item["status_basis"] = _status(status, basis, item.get("expires_at"))
    return item


def cached_page(
    hit: dict[str, Any], source_id: str, params: dict[str, Any], *, cache_only: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """旧 ICP 缓存缺少分页信息，域名解析无法确认完整性，首次联网查询时需重取。"""
    # A versioned page must be interpreted by the same adapter that produced it.
    # Pre-versioned records still use the conservative conversions below.
    version = hit.get("adapter_version")
    if version is not None and version != getattr(get_adapter(source_id), "version", None):
        return None
    pagination = hit.get("pagination")
    paged_icp = source_id == "miit_icp" and not str(params.get("icp_type")).startswith("b")
    if paged_icp and not pagination and not cache_only:
        return None
    records = [cached_record(item, source_id, hit.get("_cached_at")) for item in hit.get("records", [])]
    if not pagination and (source_id == "cac_filing" or paged_icp):
        pagination = {"returned": len(records), "unknown_total": True}
    return records, result_metadata(records, pagination)


async def cache_page(
    key: str, source_id: str, ctx: LookupContext, records: list[dict[str, Any]], *, replace: bool,
) -> None:
    """只缓存完整响应的一页，未取到的列表留给下一次查询重试。"""
    if ctx.failed_paths:
        return
    if records:
        await cache.put(key, source_id, {
            "records": records, "pagination": ctx.pagination, "kind": str(ctx.target.kind),
            "adapter_version": getattr(get_adapter(source_id), "version", None),
        })
    elif replace:
        await cache.discard(key)


def draft_to_dict(draft: LicenseDraft, source_id: str, *, cached: bool, observed_at: str | None) -> dict[str, Any]:
    status, basis = _resolve_status(draft)
    return {
        "id": None,
        "category": str(draft.category),
        "license_no": draft.license_no_raw,
        "license_no_normalized": draft.license_no_normalized,
        "scope": draft.scope,
        **record_names(source_id, draft.category, draft.payload),
        "status": status,
        "status_basis": basis,
        "issued_at": draft.issued_at,
        "expires_at": draft.expires_at,
        "authority": draft.authority,
        "source_id": source_id,
        "observed_at": observed_at,
        "confidence": draft.confidence,
        "cached": cached,
        "payload": draft.payload,
    }


def _error(institution_id: str, channel_id: str, kind: str, message: str, **extra: Any) -> dict[str, Any]:
    return {
        "ok": False,
        "outcome": "index_empty" if kind == "index_empty" else "failed",
        "records": [],
        "hint": message,
        "institution_id": institution_id,
        "channel_id": channel_id,
        "error": {"kind": kind, "message": message},
        **extra,
    }


def result_metadata(
    records: list[dict[str, Any]], pagination: dict[str, Any] | None = None,
    failed_paths: list[str] | None = None, *, snapshot: bool = False,
) -> dict[str, Any]:
    """区分无数据、明确未列入、页不完整和来源未取到；缓存和实时出口共用。"""
    hints = []
    meta: dict[str, Any] = {}
    if failed_paths:
        hints.append("以下列表未取到：" + "、".join(failed_paths))
        meta["failed_paths"] = failed_paths
    if pagination:
        meta["pagination"] = pagination
        if pagination.get("truncated"):
            total = pagination.get("total")
            text = f"本页返回 {len(records)} 条"
            if total is not None:
                text += f"，{'本地索引' if snapshot else '源站'}共 {total} 条"
            hints.append(text + "，未取全")
        if pagination.get("inconsistent"):
            hints.append("源站分页信息不一致，请复核原始页面")
        if pagination.get("unknown_total"):
            hints.append("未提供总数，无法确认是否已取全")
    if hints:
        meta.update(outcome="partial", partial=True, hint="；".join(hints))
    elif records and all(r.get("status") == "not_listed" for r in records):
        meta.update(outcome="not_listed", hint="本次观测未列入该名单")
    elif records:
        meta["outcome"] = "hit"
    else:
        meta.update(outcome="snapshot_miss" if snapshot else "live_miss", hint="本次查询未命中")
    if snapshot:
        # 新鲜度只统计当前返回的记录，不推断索引中其余行，更不改变证照状态或分页完整性。
        count = sum(r.get("stale") is True for r in records)
        meta["stale_count"] = count
        if count:
            reminder = f"本页有 {count} 条本地快照超过刷新周期，建议更新索引。资质有效性需另行核实"
            meta["hint"] = "。".join(filter(None, (meta.get("hint"), reminder)))
    return meta


async def quick_query(
    institution_id: str,
    channel_id: str,
    value: str,
    *,
    kind: str | None = None,
    page_num: int | str | None = None,
    page_size: int | str | None = None,
    mode: str = "auto",
    code: str | None = None,
    ticket: str | None = None,
    source: str | None = None,
    index_categories: set[str] | None = None,
) -> dict[str, Any]:
    """单条同步查询。不建作业、不推 SSE。返回结构即前后端契约。"""
    value = value.strip()
    if not value:
        return _error(institution_id, channel_id, "bad_request", "请输入要查询的内容（至少 1 个字符）")
    found = find_source(institution_id, channel_id, source)
    if found is None:
        return _error(
            institution_id,
            channel_id,
            "not_available",
            "该口径没有可用数据源（或指定的渠道不可用）",
        )
    institution, channel, source_spec = found

    adapter = get_adapter(source_spec.id)
    if adapter is None:
        return _error(institution_id, channel_id, "not_available", f"数据源 {source_spec.id} 未注册")

    if adapter.channel is Channel.INDEX:
        started = time.perf_counter()
        try:
            page = max(1, int(page_num or 1))
            size = max(1, min(int(page_size or 20), 100))
        except (ValueError, TypeError):
            return _error(institution_id, channel_id, "bad_request", "页码和每页条数应为整数")
        pagination = {"page": page}
        # 速查按指定口径查。聚合明确传空集时合并共享索引的两个口径，只查一次。
        categories = index_categories
        if categories is None and adapter.id == "customs_credit":
            categories = {channel.id}
        try:
            rows = await lookup_index(
                adapter.id, value, limit=size, offset=(page - 1) * size, pagination=pagination,
                categories=categories, kind=kind,
            )
        except ValueError as exc:
            return _error(institution_id, channel_id, "bad_request", str(exc))
        meta = result_metadata(rows, pagination, snapshot=True)
        if not rows and not pagination.get("total"):
            covered = (await index_stats(categories=categories)).get("by_source", {}).get(adapter.id, 0)
            if not covered:
                message = f"本地索引为空，未执行有效检索。请先运行 qualiquery index --source {adapter.id}"
                await record_call(adapter.id, ok=False, error={"kind": "index_empty", "message": message})
                return _error(institution.id, channel.id, "index_empty", message, source_id=adapter.id,
                              cached=True, pagination=pagination, elapsed_ms=int((time.perf_counter() - started) * 1000))
            meta["hint"] = f"历史快照索引 {covered} 条中未命中，不代表没有资质"
            if adapter.id == "vatsc_batch":
                meta["hint"] += "。仅含工信部部级发证，不含各省通信管理局颁发的证"
        await record_call(adapter.id, ok=True)
        return {
            "ok": True,
            "institution_id": institution.id,
            "channel_id": channel.id,
            "source_id": adapter.id,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "cached": True,
            "adapter_version": "unknown",  # Local indexes can include records collected by several versions.
            "cached_at": None,
            "records": rows,
            "raw": None,
            "error": None,
            **meta,
        }

    try:
        target = parse_target(value, kind)
    except ValueError as exc:
        return _error(institution_id, channel_id, "bad_request", str(exc))

    params: dict[str, Any] = {**adapter.default_params(), **dict(source_spec.params)}
    if page_num is not None:
        params["pageNum"] = page_num
    if page_size is not None:
        params["pageSize"] = page_size
    if code:
        params["code"] = code
    if ticket:
        params["ticket"] = ticket

    cache_key = cache.make_key(adapter.id, target.normalized, params, kind=target.kind)
    hit = None
    if mode != "force_refresh":
        hit = await cache.get(cache_key, adapter.ttl_days, kind=target.kind)
        if hit is not None and (page_hit := cached_page(hit, adapter.id, params)) is not None:
            records, meta = page_hit
            return {
                "ok": True,
                "institution_id": institution.id,
                "channel_id": channel.id,
                "source_id": adapter.id,
                "elapsed_ms": 0,
                "cached": True,
                "cached_at": hit.get("_cached_at"),
                "adapter_version": hit.get("adapter_version") or "unknown",
                "records": records,
                "raw": None,
                "error": None,
                **meta,
            }

    transport = await make_transport()
    started = time.perf_counter()
    try:
        ctx = LookupContext(
            target=target,
            transport=transport,
            params=params,
            logger=logging.getLogger(f"qualiquery.adapter.{adapter.id}"),
        )
        drafts = await adapter.lookup(ctx)
    except TransportError as exc:
        await record_call(adapter.id, ok=False, error=exc.as_dict())
        payload = _error(
            institution.id,
            channel.id,
            exc.kind,
            exc.message,
            source_id=adapter.id,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            records=[],
        )
        if ctx.failed_paths:
            payload["failed_paths"] = ctx.failed_paths
        if exc.extra:
            payload["error"]["extra"] = exc.extra
        return payload
    except Exception as exc:  # noqa: BLE001
        log.exception("速查异常 %s/%s", institution.id, channel.id)
        await record_call(adapter.id, ok=False, error={"kind": "adapter_error", "message": str(exc)})
        return _error(
            institution.id,
            channel.id,
            "adapter_error",
            str(exc),
            source_id=adapter.id,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            records=[],
        )
    finally:
        await transport.aclose()

    elapsed = int((time.perf_counter() - started) * 1000)
    observed_at = iso_now()
    records = [draft_to_dict(d, adapter.id, cached=False, observed_at=observed_at) for d in drafts]
    await record_call(adapter.id, ok=not ctx.failed_paths, error="部分列表未取到" if ctx.failed_paths else None)
    await cache_page(cache_key, adapter.id, ctx, records, replace=mode == "force_refresh" or hit is not None)
    log.info("速查 %s/%s value=%s records=%s %sms", institution.id, channel.id, target.value, len(records), elapsed)
    return {
        "ok": True,
        "institution_id": institution.id,
        "channel_id": channel.id,
        "source_id": adapter.id,
        "elapsed_ms": elapsed,
        "cached": False,
        "cached_at": None,
        "records": records,
        "raw": None,
        "error": None,
        **result_metadata(records, ctx.pagination, ctx.failed_paths),
    }
