"""一键全查：一个输入 → 该主体的全部资质（聚合视图）。

与 ``/api/quick`` 的区别：那个是「一条口径」，这个是「一个主体 × 所有口径」。
同步返回（不建作业），因为前端要的是"点一下就出一张资质矩阵"。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from qualiquery.api.deps import require_auth
from qualiquery.core import entity_batch
from qualiquery.core.entity import run_entity

router = APIRouter(tags=["entity"])


class EntityRequest(BaseModel):
    value: str = Field(min_length=1)
    format: str = "json"
    timeout: float | None = None
    concurrency: int | None = None


class EntityBatchRequest(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=entity_batch.MAX_ITEMS)
    timeout: float | None = None


@router.post("/entity")
async def post_entity(payload: EntityRequest, _user: str | None = Depends(require_auth)) -> dict:
    kwargs: dict = {"format": payload.format}
    if payload.timeout:
        kwargs["timeout"] = payload.timeout
    if payload.concurrency:
        kwargs["concurrency"] = payload.concurrency
    return await run_entity(payload.value, **kwargs)


@router.get("/entity")
async def get_entity(
    value: str,
    format: str = "json",
    timeout: float | None = None,
    _user: str | None = Depends(require_auth),
):
    """`format=md` 返回 Markdown 文本；否则返回 JSON。

    注意：**不能**在装饰器上写 `response_class=PlainTextResponse`——那会让 FastAPI
    按 text/plain 序列化 dict，默认 `format=json` 的请求直接 500
    （而且是先跑完十几个政府站才报错，用户白等几十秒）。
    """
    kwargs: dict = {"format": format}
    if timeout:
        kwargs["timeout"] = timeout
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
