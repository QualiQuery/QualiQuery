"""同步查询主体适用的公开来源，预览计划并回放保存的报告。"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from qualiquery.api.deps import require_auth
from qualiquery.core import entity_batch
from qualiquery.core.categories import Category
from qualiquery.core.entity import preview_plan, run_entity
from qualiquery.core.entity_history import comparison_candidates, read_evidence, read_snapshot

router = APIRouter(tags=["entity"])


class EntityRequest(BaseModel):
    value: str = Field(min_length=1)
    categories: list[Category] | None = Field(default=None, min_length=1)
    format: str = "json"
    kind: Literal["domain", "entity_name", "uscc"] | None = None
    mode: Literal["auto", "force_refresh"] | None = None
    total_timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    concurrency: int | None = Field(default=None, ge=1)


class EntityBatchRequest(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=entity_batch.MAX_ITEMS)
    timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)


@router.get("/entity/plan")
async def get_plan(
    value: str = Query(min_length=1),
    categories: Annotated[list[Category] | None, Query()] = None,
    _user: str | None = Depends(require_auth),
) -> dict:
    if not value.strip():
        raise HTTPException(status_code=422, detail="输入不能为空")
    return preview_plan(value, categories)


@router.get("/entity/history/{history_id}")
async def get_snapshot(history_id: int, _user: str | None = Depends(require_auth)) -> dict:
    snapshot = await read_snapshot(history_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="该历史没有可回放的快照，可能为旧版记录或已被清理")
    return snapshot


@router.get("/entity/history/{history_id}/comparisons")
async def get_comparisons(history_id: int, _user: str | None = Depends(require_auth)) -> dict:
    items = await comparison_candidates(history_id)
    if items is None:
        raise HTTPException(status_code=404, detail="找不到可比较的快照")
    return {"items": items}


@router.get("/entity/history/{history_id}/evidence/{channel_id}/{index}")
async def get_evidence(
    history_id: int, channel_id: str, index: int, _user: str | None = Depends(require_auth),
) -> dict:
    evidence = await read_evidence(history_id, channel_id, index)
    if evidence is None:
        raise HTTPException(status_code=404, detail="该条记录的提取字段不可用，可能已清理或未通过完整性校验")
    return evidence


@router.post("/entity")
async def post_entity(payload: EntityRequest, _user: str | None = Depends(require_auth)) -> dict:
    kwargs: dict = {"format": payload.format}
    if not payload.value.strip():
        raise HTTPException(status_code=422, detail="输入不能为空")
    if payload.kind:
        kwargs["kind"] = payload.kind
    if payload.mode:
        kwargs["mode"] = payload.mode
    if payload.total_timeout:
        kwargs["total_timeout"] = payload.total_timeout
    if payload.timeout:
        kwargs["timeout"] = payload.timeout
    if payload.concurrency:
        kwargs["concurrency"] = payload.concurrency
    if payload.categories:
        kwargs["categories"] = payload.categories
    return await run_entity(payload.value, **kwargs)


@router.get("/entity")
async def get_entity(
    value: str,
    format: str = "json",
    timeout: Annotated[float | None, Query(gt=0, allow_inf_nan=False)] = None,
    categories: Annotated[list[Category] | None, Query()] = None,
    _user: str | None = Depends(require_auth),
):
    """`format=md` 返回 Markdown 文本；否则返回 JSON。

    注意：**不能**在装饰器上写 `response_class=PlainTextResponse`——那会让 FastAPI
    按 text/plain 序列化 dict，默认 `format=json` 的请求直接 500
    （而且是先跑完十几个政府站才报错，用户白等几十秒）。
    """
    kwargs: dict = {"format": format}
    if not value.strip():
        raise HTTPException(status_code=422, detail="输入不能为空")
    if timeout:
        kwargs["timeout"] = timeout
    if categories:
        kwargs["categories"] = categories
    result = await run_entity(value, **kwargs)
    if format == "md":
        return PlainTextResponse(
            result["markdown"], media_type="text/markdown; charset=utf-8"
        )
    return JSONResponse(result)


@router.post("/entity/batch", status_code=202)
async def post_entity_batch(
    payload: EntityBatchRequest, _user: str | None = Depends(require_auth)
) -> dict:
    """批量一键全查：提交后在后台顺序跑，用 GET /api/entity/batch/{id} 轮询。"""
    try:
        batch = entity_batch.submit(
            payload.keywords, timeout=float(payload.timeout or 25.0)
        )
    except ValueError as exc:
        return JSONResponse(
            {"ok": False, "error": {"kind": "bad_request", "message": str(exc)}},
            status_code=400,
        )
    return {"ok": True, **batch.as_dict()}


@router.get("/entity/batch/{batch_id}")
async def get_entity_batch(batch_id: str, _user: str | None = Depends(require_auth)):
    batch = entity_batch.get(batch_id)
    if batch is None:
        return JSONResponse(
            {"ok": False, "error": {"kind": "not_found", "message": "批次不存在或已过期"}},
            status_code=404,
        )
    return {"ok": True, **batch.as_dict()}
