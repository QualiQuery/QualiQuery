"""内嵌的 MCP streamable-HTTP 服务：由 ``qualiquery serve`` 随配置启停。

设计：
- 与主 Web 服务**同进程、不同端口**：配置 ``mcp.enable=true`` 时随 ``serve`` 启动，
  绑定 ``127.0.0.1:<mcp.port>``（该传输没有认证，永远只允许回环）；
- 开关/端口变更时由配置 API 立即应用，不需要重启整个 Web 服务；
- 缺少可选依赖 ``mcp`` extra 或端口被占用时只记录错误，不拖垮主服务。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import uvicorn

log = logging.getLogger("qualiquery.mcp_http")

MCP_HTTP_HOST = "127.0.0.1"
MCP_HTTP_PATH = "/mcp"


class _EmbeddedServer(uvicorn.Server):
    """不安装进程级信号处理器的 uvicorn Server（由主服务统一收信号）。"""

    def install_signal_handlers(self) -> None:  # type: ignore[override]
        return None

    async def startup(self, sockets: Any = None) -> None:
        # uvicorn 在端口占用等启动失败时直接 sys.exit()；嵌在 Web 进程里不能让它
        # 把整个服务带走，改成普通异常交给上层记录状态。
        try:
            await super().startup(sockets=sockets)
        except SystemExit:
            raise RuntimeError(
                f"无法监听 {self.config.host}:{self.config.port}（端口可能已被占用）"
            ) from None


class McpHttpRuntime:
    """管理内嵌 streamable-HTTP MCP 服务的生命周期。"""

    def __init__(self) -> None:
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._port: int | None = None
        self._error: str | None = None
        self._lock = asyncio.Lock()

    # ---- 状态 ----
    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done() and self._server is not None

    @property
    def port(self) -> int | None:
        return self._port if self.running else None

    @property
    def error(self) -> str | None:
        return self._error

    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "host": MCP_HTTP_HOST,
            "port": self.port,
            "path": MCP_HTTP_PATH,
            "url": f"http://{MCP_HTTP_HOST}:{self._port}{MCP_HTTP_PATH}" if self.port else None,
            "error": self._error,
        }

    # ---- 生命周期 ----
    async def apply(self, enabled: bool, port: int) -> None:
        """把内嵌 MCP HTTP 服务对齐到 (enabled, port)，已满足时幂等。"""
        async with self._lock:
            if enabled and self.running and self._port == port:
                return
            await self._stop_locked()
            if not enabled:
                self._error = None
                return
            await self._start_locked(port)

    async def stop(self) -> None:
        async with self._lock:
            await self._stop_locked()

    async def _start_locked(self, port: int) -> None:
        self._error = None
        try:
            try:
                from qualiquery.mcp_server import server as mcp_server
            except ImportError as exc:
                self._error = f"缺少 MCP 依赖（请安装 qualiquery[mcp]）：{exc}"
                log.warning("内嵌 MCP HTTP 未启动：%s", self._error)
                return
            app = mcp_server.streamable_http_app(
                streamable_http_path=MCP_HTTP_PATH,
                host=MCP_HTTP_HOST,
            )
            config = uvicorn.Config(
                app,
                host=MCP_HTTP_HOST,
                port=port,
                log_level="info",
                timeout_graceful_shutdown=5,
            )
            server = _EmbeddedServer(config)
            task = asyncio.create_task(server.serve(), name=f"qualiquery-mcp-http:{port}")
            # uvicorn 完成端口绑定与 ASGI lifespan 后才把 started 置真。
            for _ in range(400):
                if getattr(server, "started", False):
                    break
                if task.done():
                    break
                await asyncio.sleep(0.025)
            if not getattr(server, "started", False):
                err = self._task_error(task)
                if not task.done():
                    server.should_exit = True
                    try:
                        await asyncio.wait_for(task, timeout=3)
                    except (TimeoutError, asyncio.CancelledError):
                        task.cancel()
                self._error = err or f"无法监听 {MCP_HTTP_HOST}:{port}"
                log.error("内嵌 MCP HTTP 启动失败：%s", self._error)
                return
            self._server = server
            self._task = task
            self._port = port
            log.info("内嵌 MCP HTTP 已启动：http://%s:%d%s", MCP_HTTP_HOST, port, MCP_HTTP_PATH)
        except Exception as exc:  # noqa: BLE001
            self._error = str(exc)
            log.exception("内嵌 MCP HTTP 启动异常")

    @staticmethod
    def _task_error(task: asyncio.Task[None]) -> str | None:
        if not task.done() or task.cancelled():
            return None
        try:
            exc = task.exception()
        except Exception:  # noqa: BLE001
            return None
        if exc is None:
            return None
        return str(exc)

    async def _stop_locked(self) -> None:
        server, task, port = self._server, self._task, self._port
        self._server = None
        self._task = None
        self._port = None
        if server is not None:
            server.should_exit = True
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=10)
            except TimeoutError:
                task.cancel()
                try:
                    await task
                except BaseException:  # noqa: BLE001
                    pass
            except BaseException as exc:  # noqa: BLE001
                if not isinstance(exc, asyncio.CancelledError):
                    log.warning("内嵌 MCP HTTP 关闭时出现异常：%s", exc)
        if port is not None and (server is not None or task is not None):
            log.info("内嵌 MCP HTTP 已停止（原端口 %d）", port)


#: 进程级单例：serve 的 lifespan 与 /api/config 共用。
runtime = McpHttpRuntime()
