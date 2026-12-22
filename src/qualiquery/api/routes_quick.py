"""速查通道：**同步**返回，不建作业。

路由层只做参数校验与序列化，真正的取数逻辑在 ``core/service.py``——
MCP 工具用的是同一份实现，避免两处实现先后腐化。
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from qualiquery.api.deps import require_auth
from qualiquery.core import cache
from qualiquery.core.institutions import list_institutions
from qualiquery.core.service import quick_query

router = APIRouter(tags=["quick"])


class QuickRequest(BaseModel):
    value: str = Field(min_length=1)
    kind: Literal["domain", "entity_name", "uscc", "license_no", "app_name"] | None = None
    pageNum: int | str | None = None
    pageSize: int | str | None = None
    mode: Literal["auto", "force_refresh"] = "auto"
    code: str | None = None
    ticket: str | None = None
    source: str | None = None


@router.get("/institutions")
async def institutions() -> dict:
    return {"items": list_institutions()}


@router.post("/quick/{institution_id}/{channel_id}")
async def quick(institution_id: str, channel_id: str, payload: QuickRequest, _user: str | None = Depends(require_auth)) -> dict:
    return await quick_query(
        institution_id,
        channel_id,
        payload.value,
        kind=payload.kind,
        page_num=payload.pageNum,
        page_size=payload.pageSize,
        mode=payload.mode,
        code=payload.code,
        ticket=payload.ticket,
        source=payload.source,
    )


@router.get("/schema")
async def schema() -> dict:
    """按资质类别返回结果表的列定义（前端渲染用）。"""
    from qualiquery.core.category_fields import schema_payload

    return schema_payload()


@router.delete("/cache")
async def clear_cache(source: str | None = None, _user: str | None = Depends(require_auth)) -> dict:
    removed = await cache.invalidate(source)
    return {"ok": True, "removed": removed}


@router.get("/cache/stats")
async def cache_stats(_user: str | None = Depends(require_auth)) -> dict:
    return await cache.stats()
