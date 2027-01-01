"""作业编排：把一次查询拆成「多源并发 → 逐源落库 → 事件推送」。

状态机：``queued → running → done | partial | failed``
- ``partial``：部分源失败。这是**常态**，不是异常——一个源被 WAF 拦了不该影响整体结果；
- ``failed``：全部源失败或根本无源可用。

DB 即队列（DESIGN D6）：没有 Redis/Celery，进程内 asyncio worker + 持久化作业行。
进程重启后 ``queued/running`` 的作业会被标记为 ``failed``（见 ``reap_orphans``）。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

from qualiquery.adapters.base import Adapter, LicenseDraft, LookupContext
from qualiquery.adapters.registry import get_adapter
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core import cache
from qualiquery.core.config import config
from qualiquery.core.db import add_history, session_scope
from qualiquery.core.events import events
from qualiquery.core.health import apply_call
from qualiquery.core.models import Job, LicenseRecord, Observation
from qualiquery.core.normalize import Target, parse_target
from qualiquery.core.ratelimit import limiter
from qualiquery.core.service import cache_page, cached_page, draft_to_dict, result_metadata
from qualiquery.core.timeutil import iso_now, observation_time
from qualiquery.net.evidence import save_raw
from qualiquery.net.factory import make_transport
from qualiquery.net.transport import TransportError

log = logging.getLogger("qualiquery.jobs")


def new_id(prefix: str = "j") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _draft_from_cached(item: dict[str, Any]) -> LicenseDraft:
    return LicenseDraft(
        category=item.get("category", ""),
        license_no_raw=item.get("license_no", "") or "",
        scope=item.get("scope"),
        status=item.get("status", "unknown"),
        status_basis=item.get("status_basis", "hit"),
        issued_at=item.get("issued_at"),
        expires_at=item.get("expires_at"),
        authority=item.get("authority"),
        confidence=float(item.get("confidence") or 0.9),
        payload=item.get("payload"),
        cached=True,
    )


class JobManager:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}

    # ---- 提交 ----
    async def submit(
        self,
        target: Target,
        source_ids: list[str],
        *,
        mode: str = "cache_then_refresh",
        params: dict[str, Any] | None = None,
        proxy: str | None = None,
    ) -> str:
        job_id = new_id()
        per_source = {
            sid: {"state": "queued", "attempt": 0, "ms": None, "records": 0, "error": None}
            for sid in source_ids
        }
        async with session_scope() as session:
            session.add(
                Job(
                    id=job_id,
                    target={
                        "value": target.value,
                        "kind": str(target.kind),
                        "normalized": target.normalized,
                        "entity_key": target.entity_key,
                    },
                    sources=source_ids,
                    mode=mode,
                    state="queued",
                    per_source=per_source,
                    count=0,
                )
            )
        task = asyncio.create_task(
            self._run(job_id, target, source_ids, params or {}, proxy, mode),
            name=f"job:{job_id}",
        )
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t, jid=job_id: self._tasks.pop(jid, None))
        return job_id

    # ---- 执行 ----
    async def _run(
        self,
        job_id: str,
        target: Target,
        source_ids: list[str],
        params: dict[str, Any],
        proxy: str | None,
        mode: str = "cache_then_refresh",
    ) -> None:
        await self._set_state(job_id, "running")
        # This gate is shared by every job in the process. A per-job semaphore
        # allowed N concurrent jobs to multiply the configured global limit.
        limiter.configure_global(config.system.global_concurrency)
        drafts: list[tuple[str, LicenseDraft, str | None, datetime]] = []

        async def run_one(source_id: str) -> None:
            adapter = get_adapter(source_id)
            if adapter is None:
                await self._mark_source(job_id, source_id, state="failed", error={"kind": "unknown_source", "message": f"未注册的数据源 {source_id}", "detail": None})
                return

            effective_params = {**adapter.default_params(), **params}
            cache_key = cache.make_key(source_id, target.normalized, effective_params, kind=target.kind)
            hit = None
            if mode != "force_refresh":
                hit = await cache.get(cache_key, adapter.ttl_days, kind=target.kind)
                page = cached_page(hit, source_id, effective_params, cache_only=mode == "cache_only") if hit else None
                if page is not None:
                    rows, meta = page
                    original_id = rows[0].get("observation_id") if rows else None
                    for row in rows:
                        observed = observation_time(row.get("observed_at")) or observation_time(hit.get("_cached_at"))
                        drafts.append((source_id, _draft_from_cached(row), row.get("observation_id"), observed))
                    await self._mark_source(
                        job_id, source_id, state="ok", ms=0, records=len(rows), cached=True,
                        cached_at=hit.get("_cached_at"), observation_id=original_id, **meta,
                    )
                    return
                if mode == "cache_only":
                    # 只查缓存却不命中：如实报错，不要伪装成「查无此证」
                    await self._mark_source(
                        job_id,
                        source_id,
                        state="failed",
                        error={"kind": "cache_miss", "message": "缓存未命中（mode=cache_only）"},
                    )
                    return

            started = datetime.now(UTC)
            transport = await make_transport(proxy=proxy)
            try:
                ctx = LookupContext(
                    target=target,
                    transport=transport,
                    params=effective_params,
                    job_id=job_id,
                    logger=logging.getLogger(f"qualiquery.adapter.{source_id}"),
                )
                async with limiter.query_lease():
                    records = await adapter.lookup(ctx)
                observed_at = iso_now()
                rows = [draft_to_dict(d, source_id, cached=False, observed_at=observed_at) for d in records]
                meta = result_metadata(rows, ctx.pagination, ctx.failed_paths)
                observation_id = await self._save_observation(job_id, source_id, adapter, target, rows, observed_at)
                for row in rows:
                    row["observation_id"] = observation_id
                await cache_page(cache_key, source_id, ctx, rows, replace=mode == "force_refresh" or hit is not None)
                for draft, row in zip(records, rows, strict=True):
                    draft.status = row["status"]
                    draft.status_basis = row["status_basis"]
                    drafts.append((source_id, draft, observation_id, datetime.fromisoformat(observed_at)))
                elapsed = int((datetime.now(UTC) - started).total_seconds() * 1000)
                await self._mark_source(
                    job_id, source_id, state="ok", ms=elapsed, records=len(records), observation_id=observation_id, **meta
                )
            except TransportError as exc:
                await self._mark_source(job_id, source_id, state="failed", error=exc.as_dict())
                log.warning("源 %s 失败：%s", source_id, exc.message)
            except Exception as exc:  # noqa: BLE001 — 适配器 bug 不应该炸掉整个作业
                await self._mark_source(
                    job_id,
                    source_id,
                    state="failed",
                    error={"kind": "adapter_error", "message": str(exc), "detail": type(exc).__name__},
                )
                log.exception("源 %s 适配器异常", source_id)
            finally:
                await transport.aclose()

        await asyncio.gather(*(run_one(sid) for sid in source_ids))

        if drafts:
            async with session_scope() as session:
                for source_id, draft, observation_id, observed_at in drafts:
                    session.add(
                        LicenseRecord(
                            id=new_id("r"),
                            job_id=job_id,
                            entity_key=target.entity_key,
                            category=str(draft.category),
                            license_no_raw=draft.license_no_raw,
                            license_no_normalized=draft.license_no_normalized,
                            scope=draft.scope,
                            status=str(draft.status),
                            status_basis=draft.status_basis,
                            issued_at=draft.issued_at,
                            expires_at=draft.expires_at,
                            authority=draft.authority,
                            source_id=source_id,
                            observation_id=observation_id,
                            observed_at=observed_at,
                            confidence=draft.confidence,
                            cached=draft.cached,
                            payload=draft.payload,
                        )
                    )

        async with session_scope() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            states = [v.get("state") for v in (job.per_source or {}).values()]
            if all(s == "ok" for s in states) and not any(v.get("partial") for v in job.per_source.values()):
                final = "done"
            elif any(s == "ok" for s in states):
                final = "partial"
            else:
                final = "failed"
            job.state = final
            job.count = len(drafts)
            job.finished_at = datetime.now(UTC)
            if drafts and config.history.save_query_history:
                await add_history(
                    session, type_="aggregate", keyword=target.value, count=len(drafts),
                    payload={"sources": source_ids, "job_id": job_id, "state": final},
                )
        events.publish(job_id, "done", {"job_id": job_id, "state": final, "records": len(drafts)})

    # ---- 落证据 ----
    async def _save_observation(
        self, job_id: str, source_id: str, adapter: Adapter, target: Target,
        rows: list[dict[str, Any]], observed_at: str,
    ) -> str:
        """把本次查询的结构化结果留痕。原始 payload 一并 gzip 落盘（DESIGN §7）。"""
        import ujson

        observation_id = new_id("o")
        summary = {
            "target": target.value,
            "kind": str(target.kind),
            "records": len(rows),
            "categories": sorted({r["category"] for r in rows}),
            "evidence_kind": "extracted_payloads",
            "status_basis": [r["status_basis"] for r in rows],
            "cached": False,
        }
        raw = ujson.dumps([r["payload"] for r in rows], ensure_ascii=False).encode()
        ref = save_raw(raw, prefix=source_id)
        async with session_scope() as session:
            session.add(
                Observation(
                    id=observation_id,
                    job_id=job_id,
                    source_id=source_id,
                    adapter_version=getattr(adapter, "version", "1"),
                    solver_version="slider:1" if getattr(adapter, "captcha_kind", None) is CaptchaKind.SLIDER_GAP else None,
                    observed_at=datetime.fromisoformat(observed_at),
                    request_digest=hashlib.sha256(f"{source_id}|{target.kind}|{target.normalized}".encode()).hexdigest(),
                    http_status=0,  # 这里保存的是提取后的字段，没有单一 HTTP 状态。
                    response_sha256=ref.sha256,
                    response_ref=ref.path,
                    response_bytes=ref.size,
                    summary=summary,
                )
            )
        return observation_id

    # ---- 状态更新 ----
    async def _set_state(self, job_id: str, state: str) -> None:
        async with session_scope() as session:
            await session.execute(update(Job).where(Job.id == job_id).values(state=state))

    async def _mark_source(self, job_id: str, source_id: str, **patch: Any) -> None:
        async with session_scope() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            per_source = dict(job.per_source or {})
            entry = dict(per_source.get(source_id) or {})
            entry.update({k: v for k, v in patch.items() if v is not None})
            per_source[source_id] = entry
            job.per_source = per_source

            # 健康度是 /sources 面板的数据来源；作业与速查共用同一份账
            await apply_call(
                session,
                source_id,
                ok=patch.get("state") == "ok",
                error=patch.get("error"),
            )
        events.publish(job_id, "source", {"source_id": source_id, **entry})


async def reap_orphans() -> int:
    """进程重启后，把上次残留的 queued/running 作业标成 failed（否则永远转圈）。"""
    async with session_scope() as session:
        result = await session.execute(select(Job.id).where(Job.state.in_(("queued", "running"))))
        ids = [row[0] for row in result.all()]
        if ids:
            await session.execute(
                update(Job)
                .where(Job.id.in_(ids))
                .values(state="failed", error={"kind": "interrupted", "message": "服务重启中断"})
            )
    return len(ids)


manager = JobManager()


def resolve_sources(source_ids: list[str] | str) -> list[str]:
    from qualiquery.adapters.registry import all_sources

    if source_ids == "all" or source_ids == ["all"]:
        return [a.id for a in all_sources()]
    return [sid for sid in source_ids if get_adapter(sid) is not None]


def target_from_payload(value: str, kind: str | None = None) -> Target:
    return parse_target(value, kind)
