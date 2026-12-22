"""请求节拍器：给「一次查询/一次刷新要连打多个请求」的适配器用。

传输层的 ``core.ratelimit`` 是**跨适配器共用**的按 host 令牌桶，默认间隔只有
0.25–0.6 s（那是给验证码那类要连打 4–5 枪的实时源调的）。对政府站按
``docs/research/sources-recon.md`` §C6 的口径再压一道「≤1 req/s」，且这道节拍
只作用于**本适配器自己**发出的连续请求，一个慢源不拖累别的源。

用法（每个查询/刷新各建一个，不放在适配器实例上，避免并发查询互相串节奏）::

    pacer = Pacer(float(ctx.params.get("min_interval", 1.0)))
    await pacer.wait()   # 发请求前
"""

from __future__ import annotations

import asyncio
import time


class Pacer:
    def __init__(self, interval: float = 1.0) -> None:
        self._interval = max(0.0, interval)
        self._last: float | None = None

    async def wait(self) -> None:
        if self._last is not None and self._interval > 0:
            gap = self._interval - (time.monotonic() - self._last)
            if gap > 0:
                await asyncio.sleep(gap)
        self._last = time.monotonic()
