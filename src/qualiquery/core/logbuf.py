"""日志环形缓冲 + SSE 推送。

参考项目用 ``log_collector`` 存内存 list；这里改成有界 ``deque`` + 订阅者队列，
这样前端 ``/api/logs/stream`` 是真的推送，而不是前端轮询。
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(slots=True)
class LogLine:
    ts: str
    level: str
    msg: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class LogBuffer:
    def __init__(self, size: int = 1000) -> None:
        self._lines: deque[LogLine] = deque(maxlen=size)
        self._subscribers: set[asyncio.Queue[LogLine]] = set()

    def recent(self, limit: int = 200) -> list[dict[str, Any]]:
        return [line.as_dict() for line in list(self._lines)[-limit:]]

    def push(self, level: str, msg: str) -> None:
        line = LogLine(ts=datetime.now(UTC).isoformat(), level=level, msg=msg)
        self._lines.append(line)
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(line)
            except asyncio.QueueFull:
                self._subscribers.discard(queue)

    async def stream(self):
        queue: asyncio.Queue[LogLine] = asyncio.Queue(maxsize=256)
        self._subscribers.add(queue)
        try:
            while True:
                line = await queue.get()
                yield line
        finally:
            self._subscribers.discard(queue)


log_buffer = LogBuffer()


class BufferHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            log_buffer.push(record.levelname, record.getMessage())
        except Exception:  # noqa: BLE001
            pass


def install_log_capture() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    handler = BufferHandler()
    handler.setLevel(logging.INFO)
    if not any(isinstance(h, BufferHandler) for h in root.handlers):
        root.addHandler(handler)

