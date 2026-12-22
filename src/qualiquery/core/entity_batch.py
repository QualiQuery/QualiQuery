"""批量一键全查（后台任务）。

为什么单独做：`/api/batch` 原本只支持 ICP 的 `type`，而「查 20 家供应商」是一键全查
最常见的用法。每个实体约 15–20 秒，同步接口会超时，所以做成**后台任务 + 轮询**：
提交后返回 `batch_id`，后台顺序跑（不并发轰炸源站），每个实体各自写一条
`QueryHistory(type=entity)`，可复核。
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from qualiquery.core.entity import run_entity

log = logging.getLogger("qualiquery.entity_batch")

MAX_ITEMS = 50
KEEP_SECONDS = 3600


@dataclass
class EntityBatch:
    id: str
    state: str = "running"  # running | done | failed
    total: int = 0
    done: int = 0
    items: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.id,
            "state": self.state,
            "total": self.total,
            "done": self.done,
            "items": self.items,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
        }


_BATCHES: dict[str, EntityBatch] = {}
_TASKS: set[asyncio.Task] = set()


def _gc() -> None:
    cutoff = time.time() - KEEP_SECONDS
    for key in [k for k, v in _BATCHES.items() if v.created_at < cutoff]:
        _BATCHES.pop(key, None)


async def _run(batch: EntityBatch, keywords: list[str], timeout: float) -> None:
    try:
        for keyword in keywords:
            item: dict[str, Any] = {"keyword": keyword, "ok": False}
            try:
                result = await run_entity(keyword, timeout=timeout)
                item.update(
                    {
                        "ok": True,
                        "records": int((result.get("summary") or {}).get("total_records") or 0),
                        "channels_ok": int((result.get("summary") or {}).get("channels_ok") or 0),
                        "history_id": result.get("history_id"),
                        "entity_name": (result.get("resolved") or {}).get("entity_name"),
                    }
                )
            except Exception as exc:  # noqa: BLE001 — 单个失败不中断整批
                log.warning("批量全查失败 keyword=%s: %s", keyword, exc)
                item["error"] = {"kind": "internal", "message": str(exc)}
            batch.items.append(item)
            batch.done += 1
        batch.state = "done"
    except Exception:  # noqa: BLE001
        log.exception("批量全查任务异常")
        batch.state = "failed"
    finally:
        batch.finished_at = time.time()


def submit(keywords: list[str], *, timeout: float = 25.0) -> EntityBatch:
    _gc()
    cleaned: list[str] = []
    for raw in keywords:
        text = str(raw or "").strip()
        if text and text not in cleaned:
            cleaned.append(text)
    if not cleaned:
        raise ValueError("keywords 为空")
    if len(cleaned) > MAX_ITEMS:
        raise ValueError(f"一次最多 {MAX_ITEMS} 个主体")

    batch = EntityBatch(id=f"eb_{uuid.uuid4().hex[:12]}", total=len(cleaned))
    _BATCHES[batch.id] = batch
    task = asyncio.create_task(_run(batch, cleaned, timeout))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return batch


def get(batch_id: str) -> EntityBatch | None:
    _gc()
    return _BATCHES.get(batch_id)
