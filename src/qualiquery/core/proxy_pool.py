"""代理池。

规格来自 `docs/research/icp-query-port-spec.md`（对参考项目取证）：
- 取用策略是 ``random.choice``，**不是轮换**；
- ``auto_maintenace`` 的真实语义不是"要不要维护"，而是「池化取用 vs 每次现取」；
- 只有 `ipv6 关闭 && tunnel 为空 && extra_api.url 有效` 时才启动。

这里只保留「池化取用」这一种语义，并把剔除逻辑写清楚——参考项目用
``proxy[7:]`` 切片剔代理，换个代理串形态就会静默失效。
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field

from qualiquery.core.config import config

log = logging.getLogger("qualiquery.proxy")


@dataclass
class ProxyEntry:
    url: str
    fetched_at: float = field(default_factory=time.monotonic)
    fails: int = 0

    def age(self) -> float:
        return time.monotonic() - self.fetched_at


def normalize_proxy(raw: str) -> str | None:
    """把 ``1.2.3.4:8080`` / ``http://1.2.3.4:8080`` / ``socks5://…`` 统一成可用的 URL。

    参考项目直接 ``f"http://{proxy}"`` 拼，遇到自带 scheme 的会拼成
    ``http://http://…``；这里按形态判断，不猜。
    """
    text = (raw or "").strip()
    if not text or " " in text or "\t" in text:
        return None
    if "://" in text:
        scheme, _, rest = text.partition("://")
        if scheme.lower() not in {"http", "https", "socks4", "socks5", "socks5h"}:
            return None
        if not rest or ":" not in rest:
            return None
        return text
    if ":" not in text:
        return None
    host, _, port = text.partition(":")
    if not host or not port.isdigit():
        return None
    return f"http://{text}"


class ProxyPool:
    def __init__(self) -> None:
        self._pool: list[ProxyEntry] = []
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None

    # ---- 生命周期 ----
    async def start(self) -> None:
        await self.refresh()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="proxy-pool")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        interval = max(1, config.proxy.extra_api.extra_interval)
        while True:
            try:
                await asyncio.sleep(interval)
                await self.refresh()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.warning("代理池刷新失败", exc_info=True)

    # ---- 取数 ----
    async def refresh(self) -> int:
        api = config.proxy.extra_api
        if not api.url:
            return 0
        import httpx

        try:
            async with httpx.AsyncClient(timeout=api.timeout) as client:
                resp = await client.get(api.url)
                resp.raise_for_status()
                text = resp.text
        except Exception as exc:  # noqa: BLE001
            log.warning("提取代理失败：%s", exc)
            return 0

        parsed: list[str] = []
        for token in text.replace(",", "\n").split():
            url = normalize_proxy(token)
            if url and len(parsed) < max(1, api.pool_num):
                parsed.append(url)

        async with self._lock:
            keep = [e for e in self._pool if e.age() < api.timeout_drop and e.url not in parsed]
            self._pool = keep + [ProxyEntry(url=u) for u in parsed]
        log.info("代理池刷新完成：本次 %s 个，池内 %s 个", len(parsed), len(self._pool))
        return len(parsed)

    async def get(self) -> str | None:
        api = config.proxy.extra_api
        async with self._lock:
            alive = [e for e in self._pool if e.age() < max(api.timeout_drop, 1) and e.fails < 3]
            if alive:
                return random.choice(alive).url
        if api.auto_maintenace:
            return None  # 池空且开启维护：交给下一次刷新，别在现场同步阻塞
        # 未开启维护语义：每次现取一条
        await self.refresh()
        async with self._lock:
            return self._pool[-1].url if self._pool else None

    async def report_failure(self, proxy: str | None) -> None:
        if not proxy:
            return
        async with self._lock:
            for entry in self._pool:
                if entry.url == proxy:
                    entry.fails += 1
                    break

    @property
    def size(self) -> int:
        return len(self._pool)


pool = ProxyPool()


def resolve_proxy() -> str | None:
    """同步解析出"该不该用代理、用哪个"。

    优先级（与参考项目一致，但去掉现场阻塞）：隧道 > 代理池；都没配置则直连。
    """
    if proxy_tunnel := config.proxy.tunnel.url:
        return proxy_tunnel
    if config.proxy.extra_api.url:
        return None  # 由调用方 await pool.get()，避免在这里阻塞事件循环
    return None


async def pick_proxy() -> str | None:
    if config.proxy.tunnel.url:
        return config.proxy.tunnel.url
    if config.proxy.extra_api.url:
        return await pool.get()
    return None
