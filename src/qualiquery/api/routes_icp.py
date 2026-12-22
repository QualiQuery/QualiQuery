"""ICP 备案直通接口（兼容参考项目 ``/query/{type}`` 的语义）。

这一层刻意保留「上游原始结构」：老用户是拿 ``params.list`` 里的字段直接用的，
换架构不该改变他们的取数方式。新架构的多源聚合走 ``/api/query``。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from qualiquery.adapters.miit_icp import icp_types, query_raw
from qualiquery.api.deps import require_auth
from qualiquery.core.config import config
from qualiquery.core.db import add_history, session_scope
from qualiquery.net.transport import ParseError, SourceBlocked, SourceUnavailable

router = APIRouter(tags=["icp"])


@router.get("/icp/types")
async def list_types() -> dict:
    return {"items": icp_types(), "allow": config.risk_avoidance.allow_type}


async def _run(icp_type: str, search: str | None, page_num: Any, page_size: Any, proxy: str | None) -> dict:
    if icp_type not in {item["type"] for item in icp_types()}:
        return {"code": 102, "msg": "不是支持的查询类型"}
    if icp_type not in config.risk_avoidance.allow_type:
        return {"code": 102, "msg": "该查询类型已被配置禁用"}
    if not search:
        return {"code": 101, "msg": "参数错误,请指定 search 参数"}
    prohibited = [s for s in config.risk_avoidance.prohibit_suffix if search.endswith(s)]
    if prohibited:
        return {"code": 405, "message": "不允许的查询内容"}

    try:
        data = await query_raw(
            icp_type, search, page_num=page_num, page_size=page_size, proxy=proxy or None
        )
    except SourceBlocked as exc:
        return {"code": 500, "message": exc.message, "error_kind": "blocked", "detail": exc.detail}
    except SourceUnavailable as exc:
        return {"code": 122, "message": exc.message, "error_kind": "unavailable"}
    except ParseError as exc:
        return {"code": 122, "message": f"解析失败：{exc.message}", "error_kind": "parse_error"}
    except ValueError as exc:
        return {"code": 102, "msg": str(exc)}

    rows = (data.get("params") or {}).get("list") or (data.get("params") or {}).get("records") or []
    async with session_scope() as session:
        await add_history(session, type_=icp_type, keyword=search, count=len(rows), payload=data)
    return data


@router.get("/icp/{icp_type}")
async def icp_get(
    icp_type: str,
    request: Request,
    _user: str | None = Depends(require_auth),
    search: str | None = None,
    pageNum: str | None = None,
    pageSize: str | None = None,
    proxy: str | None = None,
) -> dict:
    _ = request
    return await _run(icp_type, search, pageNum, pageSize, proxy)


@router.post("/icp/{icp_type}")
async def icp_post(icp_type: str, payload: dict[str, Any], _user: str | None = Depends(require_auth)) -> dict:
    return await _run(
        icp_type,
        payload.get("search"),
        payload.get("pageNum"),
        payload.get("pageSize"),
        payload.get("proxy"),
    )

