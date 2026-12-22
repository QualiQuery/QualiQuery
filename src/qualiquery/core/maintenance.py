"""Low-risk housekeeping for long-running deployments.

The service is intentionally SQLite-first, so maintenance is implemented as
small bounded SQL operations rather than a heavyweight scheduler. It runs once
at boot, every six hours in the API process, and can be invoked explicitly via
``qualiquery maintenance``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select

from qualiquery.core import cache
from qualiquery.core.config import config, store
from qualiquery.core.db import session_scope
from qualiquery.core.models import Observation, QueryHistory

log = logging.getLogger("qualiquery.maintenance")


def _evidence_root() -> Path:
    return (store.data_dir / "evidence").resolve()


def _safe_evidence_path(raw: str | None) -> Path | None:
    if not raw:
        return None
    path = Path(raw).resolve()
    root = _evidence_root()
    try:
        path.relative_to(root)
    except ValueError:
        log.warning("跳过 evidence 清理：路径不在 data/evidence 下 %s", path)
        return None
    return path


async def prune_history() -> int:
    """Keep the configured newest history rows, even if old versions exceeded it."""
    async with session_scope() as session:
        total = int((await session.scalar(select(func.count(QueryHistory.id)))) or 0)
        overflow = total - max(1, config.history.max_rows)
        if overflow <= 0:
            return 0
        ids = (
            await session.scalars(
                select(QueryHistory.id).order_by(QueryHistory.created_at.asc()).limit(overflow)
            )
        ).all()
        if not ids:
            return 0
        await session.execute(delete(QueryHistory).where(QueryHistory.id.in_(ids)))
        return len(ids)


async def prune_evidence() -> int:
    """Remove old raw response files but retain observation metadata and hashes."""
    cutoff = datetime.now(UTC) - timedelta(days=max(1, config.cache.evidence_keep_months) * 30)
    removed = 0
    async with session_scope() as session:
        observations = (
            await session.scalars(
                select(Observation).where(Observation.observed_at < cutoff, Observation.response_ref.is_not(None))
            )
        ).all()
        for observation in observations:
            path = _safe_evidence_path(observation.response_ref)
            if path and path.is_file():
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    log.warning("删除 evidence 失败：%s", path, exc_info=True)
            # Keep the audit row, digest and time; mark the raw body as expired.
            observation.response_ref = None
            observation.response_bytes = 0
    return removed


async def run_maintenance() -> dict[str, int]:
    expired_cache = await cache.cleanup_expired()
    removed_evidence = await prune_evidence()
    pruned_history = await prune_history()
    result = {
        "expired_cache": expired_cache,
        "removed_evidence": removed_evidence,
        "pruned_history": pruned_history,
    }
    log.info("维护完成：%s", result)
    return result
