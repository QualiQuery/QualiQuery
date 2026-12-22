"""按 host 的令牌桶限速。

参考项目用全局固定并发（`detail_concurrency: 5`），本项目必须分桶：
一个慢站不能拖死整批查询（DESIGN §4.2）。
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field


class DynamicGate:
    """A resizable async gate that does not strand permits on config reload."""

    def __init__(self, limit: int) -> None:
        self._limit = max(1, int(limit))
        self._active = 0
        self._condition = asyncio.Condition()

    async def acquire(self) -> None:
        async with self._condition:
            await self._condition.wait_for(lambda: self._active < self._limit)
            self._active += 1

    async def release(self) -> None:
        async with self._condition:
            self._active = max(0, self._active - 1)
            self._condition.notify_all()

    async def __aenter__(self) -> DynamicGate:
        await self.acquire()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.release()

    def configure(self, limit: int) -> None:
        self._limit = max(1, int(limit))
        try:
            asyncio.get_running_loop().create_task(self._wake_waiters())
        except RuntimeError:
            pass

    async def _wake_waiters(self) -> None:
        async with self._condition:
            self._condition.notify_all()


@dataclass
class HostBudget:
    concurrency: int = 1
    # 单次查询要连打 4-5 个请求（auth / 取图 / 校验 / 查询），
    # 间隔设得太宽会把一次速查拖到十几秒。抖动仍然保留，只是幅度收到亚秒级。
    min_interval: tuple[float, float] = (0.25, 0.6)
    _sem: asyncio.Semaphore = field(init=False, repr=False)
    _next_at: float = field(default=0.0, init=False, repr=False)
    _lock: asyncio.Lock = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._sem = asyncio.Semaphore(self.concurrency)
        self._lock = asyncio.Lock()

    async def _wait_turn(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._next_at > now:
                await asyncio.sleep(self._next_at - now)
                now = time.monotonic()
            # 每次重新采样抖动，避免固定节拍被行为分析识别
            self._next_at = now + random.uniform(*self.min_interval)


class RateLimiter:
    """全局并发 + 每 host 独立节奏。"""

    def __init__(self, *, global_concurrency: int = 6) -> None:
        self._global = DynamicGate(global_concurrency)
        self._query = DynamicGate(global_concurrency)
        self._hosts: dict[str, HostBudget] = {}

    def configure_global(self, concurrency: int) -> None:
        """Apply the same limit to HTTP requests and whole-source lookups."""
        self._global.configure(concurrency)
        self._query.configure(concurrency)

    def query_lease(self) -> DynamicGate:
        return self._query

    def host_budget(self, host: str) -> HostBudget:
        if host not in self._hosts:
            self._hosts[host] = HostBudget()
        return self._hosts[host]

    def configure(self, host: str, concurrency: int, min_interval: tuple[float, float]) -> None:
        budget = HostBudget(concurrency=concurrency, min_interval=min_interval)
        self._hosts[host] = budget

    class _Lease:
        def __init__(self, limiter: RateLimiter, host: str) -> None:
            self._limiter = limiter
            self._host = host
            self._budget: HostBudget | None = None

        async def __aenter__(self) -> None:
            await self._limiter._global.acquire()
            try:
                self._budget = self._limiter.host_budget(self._host)
                await self._budget._sem.acquire()
                try:
                    await self._budget._wait_turn()
                except BaseException:
                    self._budget._sem.release()
                    self._budget = None
                    raise
            except BaseException:
                await self._limiter._global.release()
                raise

        async def __aexit__(self, *exc: object) -> None:
            if self._budget is not None:
                self._budget._sem.release()
            await self._limiter._global.release()

    def lease(self, host: str) -> _Lease:
        return RateLimiter._Lease(self, host)


limiter = RateLimiter()
