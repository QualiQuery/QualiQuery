"""源健康度记账。作业通道与速查通道共用同一份账，否则 /sources 面板会说谎。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.dialects.sqlite import insert

from qualiquery.core.db import session_scope
from qualiquery.core.models import SourceState


async def apply_call(
    session, source_id: str, *, ok: bool, error: dict[str, Any] | str | None = None
) -> None:
    """在调用方已有的 session 里记账，避免再开一个连接（SQLite 上会互相锁）。"""
    # 同一来源的多个口径经常同时完成。先查再写会在首次使用时撞主键，随后也会丢计数。
    fields: dict[str, Any] = {}
    if ok:
        fields["last_ok_at"] = datetime.now(UTC)
    elif error is not None:
        if isinstance(error, dict):
            fields["last_error"] = f"{error.get('kind')}: {error.get('message')}"
        else:
            fields["last_error"] = str(error)
        fields["last_error_at"] = datetime.now(UTC)
    statement = insert(SourceState).values(source_id=source_id, total=1, ok=int(ok), **fields)
    await session.execute(statement.on_conflict_do_update(
        index_elements=[SourceState.source_id],
        set_={"total": SourceState.total + 1, "ok": SourceState.ok + int(ok), **fields},
    ))


async def record_call(
    source_id: str, *, ok: bool, error: dict[str, Any] | str | None = None
) -> None:
    async with session_scope() as session:
        await apply_call(session, source_id, ok=ok, error=error)
