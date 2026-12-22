"""源健康度记账。作业通道与速查通道共用同一份账，否则 /sources 面板会说谎。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from qualiquery.core.db import session_scope
from qualiquery.core.models import SourceState


async def apply_call(
    session, source_id: str, *, ok: bool, error: dict[str, Any] | str | None = None
) -> None:
    """在调用方已有的 session 里记账，避免再开一个连接（SQLite 上会互相锁）。"""
    state = await session.get(SourceState, source_id) or SourceState(source_id=source_id)
    state.total = (state.total or 0) + 1
    if ok:
        state.ok = (state.ok or 0) + 1
        state.last_ok_at = datetime.now(UTC)
    elif error is not None:
        if isinstance(error, dict):
            state.last_error = f"{error.get('kind')}: {error.get('message')}"
        else:
            state.last_error = str(error)
        state.last_error_at = datetime.now(UTC)
    session.add(state)


async def record_call(
    source_id: str, *, ok: bool, error: dict[str, Any] | str | None = None
) -> None:
    async with session_scope() as session:
        await apply_call(session, source_id, ok=ok, error=error)
