"""作业事件总线：per-job 多订阅者推送（SSE 用）。"""

from __future__ import annotations

import asyncio
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._queues: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    def subscribe(self, job_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=512)
        self._queues.setdefault(job_id, set()).add(queue)
        return queue

    def unsubscribe(self, job_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._queues.get(job_id)
        if subs:
            subs.discard(queue)
            if not subs:
                self._queues.pop(job_id, None)

    def publish(self, job_id: str, kind: str, data: dict[str, Any]) -> None:
        for queue in list(self._queues.get(job_id, ())):
            try:
                queue.put_nowait({"event": kind, "data": data})
            except asyncio.QueueFull:
                pass


events = EventBus()

