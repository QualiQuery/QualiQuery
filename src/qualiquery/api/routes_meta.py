"""元信息：健康检查、数据源、历史、配置、日志。"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import JSON, delete, func, select, type_coerce

from qualiquery import __version__
from qualiquery.adapters.registry import all_sources
from qualiquery.api.deps import require_auth
from qualiquery.api.schemas import ConfigUpdate
from qualiquery.core.config import active_profile, config, reload_config, store
from qualiquery.core.db import session_scope
from qualiquery.core.indexer import index_stats, refresh_source
from qualiquery.core.logbuf import log_buffer
from qualiquery.core.mcp_http_runtime import runtime as mcp_http_runtime
from qualiquery.core.models import QueryHistory, SourceState
from qualiquery.core.ratelimit import limiter
from qualiquery.core.security import hash_password, is_hashed
from qualiquery.core.timeutil import iso

router = APIRouter(tags=["meta"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": __version__, "sources": len(all_sources())}


@router.get("/sources")
async def sources() -> dict:
    async with session_scope() as session:
        states = {s.source_id: s for s in (await session.scalars(select(SourceState))).all()}
    items = []
    for adapter in all_sources():
        desc = adapter.descriptor().as_dict()
        state = states.get(adapter.id)
        total = state.total if state else 0
        ok = state.ok if state else 0
        desc["health"] = {
            "total": total,
            "ok": ok,
            "ok_rate": round(ok / total, 3) if total else 0.0,
            "last_ok": iso(state.last_ok_at) if state else None,
            "last_error": state.last_error if state else None,
            "last_error_at": iso(state.last_error_at) if state else None,
        }
        items.append(desc)
    return {"items": items}


@router.get("/history")
async def history(
    _user: str | None = Depends(require_auth),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    type: str | None = None,
) -> dict:
    async with session_scope() as session:
        # Keep the large archived report out of list responses and the Python heap.
        stmt = select(
            QueryHistory.id, QueryHistory.type, QueryHistory.keyword, QueryHistory.result_count,
            QueryHistory.created_at,
            type_coerce(func.json_remove(QueryHistory.payload, "$._snapshot_v1"), JSON).label("payload"),
        ).order_by(QueryHistory.created_at.desc(), QueryHistory.id.desc())
        count_stmt = select(func.count(QueryHistory.id))
        if type:
            stmt = stmt.where(QueryHistory.type == type)
            count_stmt = count_stmt.where(QueryHistory.type == type)
        rows = (await session.execute(stmt.limit(limit).offset(offset))).all()
        total = (await session.scalar(count_stmt)) or 0
    return {
        "items": [
            {
                "id": r.id,
                "type": r.type,
                "keyword": r.keyword,
                "result_count": r.result_count,
                "created_at": iso(r.created_at),
                "payload": r.payload,
            }
            for r in rows
        ],
        "total": total,
    }


@router.delete("/history/{history_id}")
async def delete_history(history_id: int, _user: str | None = Depends(require_auth)) -> dict:
    async with session_scope() as session:
        await session.execute(delete(QueryHistory).where(QueryHistory.id == history_id))
    return {"ok": True}


@router.delete("/history")
async def clear_history(_user: str | None = Depends(require_auth)) -> dict:
    async with session_scope() as session:
        result = await session.execute(delete(QueryHistory))
    return {"ok": True, "deleted": result.rowcount or 0}


@router.get("/config")
async def get_config(_user: str | None = Depends(require_auth)) -> dict:
    # `profile` 决定前端的分支：desktop 隐藏「监听地址/端口/托管 Web UI」，
    # 并显示托盘/自启（behavior）相关项。
    #
    # 注意：`active_profile` 是**模块级函数**，不是 AppConfig 的属性。
    # 早先写成 `getattr(config, "active_profile", lambda: "server")()` 会永远拿到兜底值，
    # 于是桌面端也显示 host/port —— 这个坑别踩第二次。
    profile = active_profile(store.home)
    return {
        "config": store.public(),
        "profile": profile,
        "mcp_http": mcp_http_runtime.status(),
        "editable": [
            "system",
            "captcha",
            "proxy",
            "risk_avoidance",
            "log",
            "history",
            "auth",
            "mcp",
            "cache",
            "behavior",
            "update",
        ],
    }


@router.put("/config")
async def put_config(payload: ConfigUpdate, _user: str | None = Depends(require_auth)) -> dict:
    patch: dict[str, Any] = payload.config or {}
    auth_patch = patch.get("auth")
    if isinstance(auth_patch, dict):
        # /config deliberately returns ********. If the settings page sends
        # that redacted value back together with an unrelated change, preserve
        # the real stored hash instead of replacing the password with asterisks.
        existing_passwords = {user.username: user.password for user in config.auth.users}
        for user in auth_patch.get("users", []) or []:
            if not isinstance(user, dict):
                continue
            username = str(user.get("username") or "")
            password = user.get("password")
            if password == "********" and username in existing_passwords:
                user["password"] = existing_passwords[username]
            elif password and not is_hashed(str(password)):
                user["password"] = hash_password(str(password))
    old = config
    try:
        new = store.save(patch)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"配置校验失败：{exc}") from exc
    reload_config()
    limiter.configure_global(new.system.global_concurrency)
    # MCP 开关与端口无需重启主服务：立即对齐内嵌 HTTP MCP 的运行状态。
    await mcp_http_runtime.apply(new.mcp.enable, new.mcp.port)
    restart_required = (old.system.host, old.system.port) != (new.system.host, new.system.port)
    return {"ok": True, "restart_required": restart_required, "mcp_http": mcp_http_runtime.status()}


@router.get("/logs/recent")
async def logs_recent(
    _user: str | None = Depends(require_auth),
    limit: int = Query(200, ge=1, le=2000)) -> dict:
    return {"items": log_buffer.recent(limit)}


@router.post("/index/{source_id}/refresh")
async def refresh_index(
    source_id: str,
    _user: str | None = Depends(require_auth),
    start: int | None = None,
    scan: int | None = None,
    max_items: int | None = None,
) -> dict:
    """手动刷新索引型数据源（如发放名单）。小范围刷新是秒级的，大范围请用 CLI。"""
    try:
        stats = await refresh_source(source_id, start=start, scan=scan, max_items=max_items)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, **stats}


@router.get("/index/stats")
async def get_index_stats(_user: str | None = Depends(require_auth)) -> dict:
    return await index_stats()


@router.get("/logs/stream")
async def logs_stream(_user: str | None = Depends(require_auth)) -> StreamingResponse:
    async def generator():
        # 先补最近 100 行，再持续推送
        for line in log_buffer.recent(100):
            yield f"event: log\ndata: {json.dumps(line, ensure_ascii=False)}\n\n"
        async for line in log_buffer.stream():
            yield f"event: log\ndata: {json.dumps(line.as_dict(), ensure_ascii=False)}\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
