"""聚合查询：作业提交、进度 SSE、主体视图、证据读取、批量。"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from qualiquery.api.deps import require_auth
from qualiquery.api.schemas import BatchRequest, QueryAccepted, QueryRequest, job_to_dict, record_to_dict
from qualiquery.core.categories import all_categories
from qualiquery.core.db import session_scope
from qualiquery.core.events import events
from qualiquery.core.jobs import manager, resolve_sources, target_from_payload
from qualiquery.core.models import Job, LicenseRecord, Observation
from qualiquery.core.serializers import entity_to_dict
from qualiquery.core.timeutil import iso

router = APIRouter(tags=["query"])


@router.post("/query", status_code=202, response_model=QueryAccepted)
async def submit_query(payload: QueryRequest, _user: str | None = Depends(require_auth)) -> QueryAccepted:
    try:
        target = target_from_payload(payload.target.value, payload.target.kind)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    planned = resolve_sources(payload.sources)
    if not planned:
        raise HTTPException(status_code=400, detail="没有匹配的数据源")

    job_id = await manager.submit(
        target,
        planned,
        mode=payload.mode,
        params=payload.options or {},
    )
    return QueryAccepted(
        job_id=job_id,
        resolved_target={
            "kind": str(target.kind),
            "normalized": target.normalized,
            "entity_key": target.entity_key,
        },
        planned_sources=planned,
    )


@router.get("/jobs")
async def list_jobs(_user: str | None = Depends(require_auth), limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0), state: str | None = None) -> dict:
    async with session_scope() as session:
        stmt = select(Job).order_by(Job.created_at.desc())
        count_stmt = select(func.count(Job.id))
        if state:
            stmt = stmt.where(Job.state == state)
            count_stmt = count_stmt.where(Job.state == state)
        jobs = (await session.scalars(stmt.limit(limit).offset(offset))).all()
        total = (await session.scalar(count_stmt)) or 0
        # 列表只需要计数与进度，不要把每个作业的全部 payload 嵌入响应。
        # 详情接口才加载 records，避免历史作业一多就产生巨大的 JSON。
        items = []
        for job in jobs:
            data = job_to_dict(job)
            data["records"] = []
            items.append(data)
    return {"items": items, "total": total}


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, _user: str | None = Depends(require_auth)) -> dict:
    async with session_scope() as session:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="作业不存在")
        records = (
            await session.scalars(select(LicenseRecord).where(LicenseRecord.job_id == job_id))
        ).all()
    data = job_to_dict(job)
    data["records"] = [record_to_dict(r) for r in records]
    return data


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: str, _user: str | None = Depends(require_auth)) -> dict:
    """只重试失败的源——成功的源不必再打一次（对源站友好，也是缓存思路的延伸）。"""
    async with session_scope() as session:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="作业不存在")
        failed = [
            sid
            for sid, info in (job.per_source or {}).items()
            if (info or {}).get("state") not in ("ok",)
        ]
        target = target_from_payload(str((job.target or {}).get("value", "")), (job.target or {}).get("kind"))
        mode = job.mode
    if not failed:
        return {"ok": True, "job_id": job_id, "retried": []}
    new_job = await manager.submit(target, failed, mode=mode)
    return {"ok": True, "job_id": new_job, "retried": failed}


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str, _user: str | None = Depends(require_auth)) -> StreamingResponse:
    async with session_scope() as session:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="作业不存在")
        snapshot = job_to_dict(job)

    queue = events.subscribe(job_id)

    async def generator():
        try:
            yield f"event: snapshot\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
            if snapshot.get("state") in ("done", "partial", "failed"):
                yield f"event: done\ndata: {json.dumps({'job_id': job_id, 'state': snapshot['state']}, ensure_ascii=False)}\n\n"
                return
            while True:
                try:
                    item: dict[str, Any] = await asyncio.wait_for(queue.get(), timeout=25)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'], ensure_ascii=False)}\n\n"
                if item["event"] in ("done", "error"):
                    return
        finally:
            events.unsubscribe(job_id, queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/batch", status_code=202)
async def submit_batch(payload: BatchRequest, _user: str | None = Depends(require_auth)) -> dict:
    """批量 = 多个作业。返回首个 job_id 便于前端跳转，同时给全量列表。"""
    from qualiquery.adapters.miit_icp import TYPE_MAP

    if payload.type not in TYPE_MAP:
        raise HTTPException(status_code=400, detail="不是支持的查询类型")
    keywords = [k.strip() for k in payload.keywords if k and k.strip()]
    if not keywords:
        raise HTTPException(status_code=400, detail="关键词为空")

    job_ids: list[str] = []
    for keyword in keywords[:200]:
        target = target_from_payload(keyword)
        job_ids.append(
            await manager.submit(
                target,
                ["miit_icp"],
                mode="cache_then_refresh",
                params={"icp_type": payload.type, "pageNum": payload.pageNum, "pageSize": payload.pageSize},
            )
        )
    return {"job_id": job_ids[0], "job_ids": job_ids, "count": len(job_ids)}


@router.get("/entities/{key}")
async def entity(
    key: str,
    _user: str | None = Depends(require_auth),
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> dict:
    async with session_scope() as session:
        base = select(LicenseRecord).where(LicenseRecord.entity_key == key)
        total = int((await session.scalar(select(func.count(LicenseRecord.id)).where(LicenseRecord.entity_key == key))) or 0)
        categories = set((await session.scalars(select(LicenseRecord.category).where(LicenseRecord.entity_key == key).distinct())).all())
        records = (
            await session.scalars(base.order_by(LicenseRecord.observed_at.desc()).limit(limit).offset(offset))
        ).all()
    data = entity_to_dict(key, list(records))
    data["total"] = total
    data["offset"] = offset
    data["limit"] = limit
    data["has_more"] = offset + len(records) < total
    data["missing_categories"] = [c for c in all_categories() if c not in categories]
    return data


@router.get("/observations/{observation_id}")
async def observation(observation_id: str, _user: str | None = Depends(require_auth)) -> dict:
    async with session_scope() as session:
        obs = await session.get(Observation, observation_id)
        if obs is None:
            raise HTTPException(status_code=404, detail="证据不存在")
    return {
        "id": obs.id,
        "source_id": obs.source_id,
        "adapter_version": obs.adapter_version,
        "solver_version": obs.solver_version,
        "observed_at": iso(obs.observed_at),
        "http_status": obs.http_status,
        "response_sha256": obs.response_sha256,
        "response_ref": obs.response_ref,
        "response_bytes": obs.response_bytes,
        "summary": obs.summary,
    }
