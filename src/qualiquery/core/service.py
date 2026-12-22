"""查询服务层：HTTP 路由与 MCP 工具共用同一份实现。

抽出这层的直接原因：速查逻辑一开始只写在路由里，接 MCP 时就要复制一遍——
复制出来的第二份必然先腐化。现在 `quick_query` 是唯一 owner。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from qualiquery.adapters.base import LicenseDraft, LookupContext
from qualiquery.adapters.registry import get_adapter
from qualiquery.core import cache
from qualiquery.core.health import record_call
from qualiquery.core.indexer import lookup_index
from qualiquery.core.institutions import find_source
from qualiquery.core.normalize import parse_target
from qualiquery.core.timeutil import iso_now
from qualiquery.net.factory import make_transport
from qualiquery.net.transport import TransportError

log = logging.getLogger("qualiquery.service")


def _resolve_status(draft: LicenseDraft) -> tuple[str, str]:
    """把「命中」翻译成「状态」，并说明依据。

    专业尽调的核心诉求：**「源站返回了这条记录」不等于「这张证现在有效」**。
    规则：
    1. 适配器显式给了状态（basis=source）→ 用它；
    2. 没给状态但有 expires_at → 与今天比较，得出 expired / valid（basis=expiry）；
    3. 两者都没有 → UNKNOWN（basis=hit）。宁可显示「未知」，也不要把命中当有效。
    """
    if draft.status_basis == "source" and draft.status:
        return str(draft.status), "source"

    expiry = (draft.expires_at or "").strip()
    if expiry:
        try:
            from datetime import date
            from datetime import datetime as _dt

            text = expiry.replace("/", "-").replace(".", "-").strip()
            if len(text) >= 10:
                end = _dt.strptime(text[:10], "%Y-%m-%d").date()
                return ("expired" if end < date.today() else "valid"), "expiry"
        except ValueError:
            pass

    return "unknown", "hit"


def draft_to_dict(draft: LicenseDraft, source_id: str, *, cached: bool, observed_at: str | None) -> dict[str, Any]:
    status, basis = _resolve_status(draft)
    return {
        "id": None,
        "category": str(draft.category),
        "license_no": draft.license_no_raw,
        "license_no_normalized": draft.license_no_normalized,
        "scope": draft.scope,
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
        "institution_id": institution_id,
        "channel_id": channel_id,
        "error": {"kind": kind, "message": message},
        **extra,
    }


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

    # 索引型源：不联网、不走验证码，直接查本地索引
    from qualiquery.adapters.base import Channel as _Channel

    if adapter.channel is _Channel.INDEX:
        _started = time.perf_counter()
        rows = await lookup_index(adapter.id, value)
        _elapsed = int((time.perf_counter() - _started) * 1000)
        # 索引分支也要记健康度，否则 /api/sources 上这三个源永远是 total=0 / ok_rate=0
        await record_call(adapter.id, ok=True)
        if not rows:
            from qualiquery.core.indexer import index_stats

            stats = await index_stats()
            covered = stats.get("by_source", {}).get(adapter.id, 0)
            return {
                "ok": True,
                "institution_id": institution.id,
                "channel_id": channel.id,
                "source_id": adapter.id,
                "elapsed_ms": _elapsed,
                "cached": True,
                "cached_at": None,
                "records": [],
                "raw": None,
                "error": None,
                "hint": (
                    f"本地索引 {covered} 条中未命中。该渠道是历史批次快照，"
                    f"可用 qualiquery index {adapter.id} 扩大扫描范围"
                    + (
                        "；另外该名单只含工信部**部级**发证（B1/B2…），"
                        "各省通信管理局颁发的证（如 渝A2…、京B2…）不在其中，"
                        "要查当前有效性请用「增值电信业务经营许可」（需人工输码）"
                        if adapter.id == "vatsc_batch"
                        else ""
                    )
                ),
            }
        return {
            "ok": True,
            "institution_id": institution.id,
            "channel_id": channel.id,
            "source_id": adapter.id,
            "elapsed_ms": _elapsed,
            "cached": True,
            "cached_at": None,
            "records": rows,
            "raw": None,
            "error": None,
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

    cache_key = cache.make_key(adapter.id, target.normalized, params)
    if mode != "force_refresh":
        hit = await cache.get(cache_key, adapter.ttl_days)
        if hit is not None:
            records = []
            for cached_record in hit.get("records", []):
                item = dict(cached_record, cached=True)
                if "status_basis" not in item:
                    # 旧缓存是「默认 VALID」时代写进去的，没有依据；
                    # 直接沿用会把 bug 永久固化，所以降级为 unknown/hit。
                    if item.get("status") == "valid":
                        item["status"] = "unknown"
                    item["status_basis"] = "hit"
                records.append(item)
            return {
                "ok": True,
                "institution_id": institution.id,
                "channel_id": channel.id,
                "source_id": adapter.id,
                "elapsed_ms": 0,
                "cached": True,
                "cached_at": hit.get("_cached_at"),
                "records": records,
                "raw": None,
                "error": None,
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
    await record_call(adapter.id, ok=True)
    # 空结果不进缓存：公示有时间差，"这次没查到"不等于"未备案"
    if records:
        await cache.put(cache_key, adapter.id, {"records": records})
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
    }
