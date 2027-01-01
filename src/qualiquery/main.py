"""应用入口：FastAPI 装配 + 静态前端托管 + CLI。

单端口形态（DESIGN D2）：``uvicorn qualiquery.main:app`` 同时提供 ``/api/*``
与 ``apps/web/dist`` 的前端产物。前端构建产物不存在时，``/`` 返回一个提示页，
不报错——这样后端可以先独立跑起来。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from qualiquery import __version__

log = logging.getLogger("qualiquery")


def _resolve_web_dist() -> Path:
    """Resolve packaged UI resources, preferring Tauri resources then PyInstaller data."""
    configured = os.environ.get("QUALIQUERY_WEB_DIST")
    if configured:
        candidate = Path(configured).resolve()
        if (candidate / "index.html").is_file():
            return candidate

    # PyInstaller --onefile extracts --add-data assets under _MEIPASS. This
    # fallback makes the sidecar resilient to platform-specific resource_dir paths.
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidate = Path(bundle_root) / "web-dist"
        if (candidate / "index.html").is_file():
            return candidate.resolve()

    packaged = Path(__file__).resolve().parent / "web_dist"
    if (packaged / "index.html").is_file():
        return packaged
    # Editable installs can use a separate QUALIQUERY_HOME without losing the UI.
    source = Path(__file__).resolve().parents[2] / "apps" / "web" / "dist"
    if (source / "index.html").is_file():
        return source
    from qualiquery.core.config import store

    return (store.home / "apps" / "web" / "dist").resolve()


async def _maintenance_loop(stop: asyncio.Event) -> None:
    from qualiquery.core.maintenance import run_maintenance

    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=6 * 60 * 60)
        except TimeoutError:
            try:
                await run_maintenance()
            except Exception:  # noqa: BLE001
                log.exception("后台维护失败")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from qualiquery.core.config import config, store, validate_runtime_security
    from qualiquery.core.db import dispose_db, init_db
    from qualiquery.core.jobs import reap_orphans
    from qualiquery.core.logbuf import install_log_capture
    from qualiquery.core.maintenance import run_maintenance
    from qualiquery.core.mcp_http_runtime import runtime as mcp_http_runtime
    from qualiquery.core.proxy_pool import pool as proxy_pool
    from qualiquery.net.ipv6_pool import ipv6_pool

    install_log_capture()
    await init_db()
    reaped = await reap_orphans()
    validate_runtime_security()
    if not config.auth.enable and config.system.host in ("127.0.0.1", "localhost", "::1"):
        log.warning("认证未启用：当前仅允许本机访问；公开部署前请启用 auth.enable 并设置强密码")
    if config.proxy.local_ipv6_pool.enable:
        await ipv6_pool.start()
    elif config.proxy.extra_api.url and not config.proxy.tunnel.url:
        await proxy_pool.start()
    # MCP HTTP 与 Web 服务同进程、不同端口；开关/端口变更由 /api/config 热应用。
    await mcp_http_runtime.apply(config.mcp.enable, config.mcp.port)
    maintenance = await run_maintenance()
    stop = asyncio.Event()
    maintenance_task = asyncio.create_task(_maintenance_loop(stop), name="maintenance")
    log.info("QualiQuery %s 启动 | 数据目录 %s | 清理残留作业 %s 个 | 维护 %s", __version__, store.data_dir, reaped, maintenance)
    yield
    stop.set()
    maintenance_task.cancel()
    await asyncio.gather(maintenance_task, return_exceptions=True)
    await mcp_http_runtime.stop()
    await proxy_pool.stop()
    await dispose_db()


def create_app() -> FastAPI:
    from qualiquery.api import build_router
    from qualiquery.core.config import active_profile, store

    app = FastAPI(
        title="QualiQuery",
        version=__version__,
        description="国内资质证照查询的一站式聚合层",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://tauri.localhost",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _static_cache_headers(request: Request, call_next):
        response = await call_next(request)
        # Vite emits content-hashed assets; immutable caching removes repeated
        # reload latency without risking stale HTML or API responses.
        if request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError):
        """把 FastAPI 的英文 422 换成前后端约定好的错误结构。

        之前空输入会返回 `[{"type":"string_too_short","msg":"String should have at least
        1 character"}]`——用户看不懂，也不知道下一步该做什么。
        """
        details = [
            {"field": ".".join(str(p) for p in err.get("loc", [])), "msg": err.get("msg")}
            for err in exc.errors()
        ]
        fields = {item["field"] for item in details}
        if any(field.endswith("target.value") for field in fields):
            message = "请输入要查询的内容（至少 1 个字符）"
        elif any(field.endswith("keywords") for field in fields):
            message = "关键词不能为空，至少提供一个非空关键词"
        else:
            message = "请求参数无效，请检查输入后重试"
        return JSONResponse(
            status_code=422,
            content={
                "ok": False,
                "error": {"kind": "bad_request", "message": message, "detail": details},
            },
        )

    app.include_router(build_router(), prefix="/api")

    @app.get("/api/profile", include_in_schema=False)
    async def _profile() -> dict[str, str]:
        """运行形态标记：``desktop`` / ``server``。

        桌面客户端由 Tauri 壳层拉起本进程并固定监听 127.0.0.1，``config.yml`` 里的
        ``system.host / port / web_ui`` 对用户没有意义；前端据此把这三项收起来。
        放在这里而不是 ``api`` 包里，是因为这条与「配置能力」无关，只是一句事实声明。
        """
        return {"profile": active_profile(store.home), "version": __version__}

    _mount_web(app)
    return app


def _mount_web(app: FastAPI) -> None:
    web_dist = _resolve_web_dist()
    if (web_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            return HTMLResponse("Not Found", status_code=404)
        candidate = (web_dist / full_path).resolve()
        if web_dist.exists() and candidate.is_relative_to(web_dist.resolve()) and candidate.is_file():
            return FileResponse(candidate)
        index = web_dist / "index.html"
        if index.is_file():
            return FileResponse(index)
        return HTMLResponse(
            "<h2>QualiQuery 后端已启动</h2>"
            "<p>前端产物尚未构建。开发模式请运行 "
            "<code>pnpm --dir apps/web dev</code>（默认 5173），"
            "或在 <code>apps/web</code> 执行 <code>pnpm build</code> 后刷新本页。</p>"
            f"<p>API 文档：<a href='/docs'>/docs</a>　版本 {__version__}</p>",
            status_code=200,
        )


def __getattr__(name: str) -> FastAPI | Path:
    """保留 ASGI 和打包入口，避免 CLI 自检或安装预览先读取配置、创建数据库目录。"""
    value: FastAPI | Path
    if name == "app":
        value = create_app()
    elif name == "WEB_DIST":
        value = _resolve_web_dist()
    else:
        raise AttributeError(name)
    globals()[name] = value
    return value


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="qualiquery", description=f"QualiQuery v{__version__}")
    parser.add_argument(
        "command",
        nargs="?",
        default="serve",
        choices=[
            "serve",
            "version",
            "sources",
            "mcp",
            "mcp-http",
            "mcp-install",
            "mcp-doctor",
            "cache",
            "maintenance",
            "index",
        ],
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--reload", action="store_true")
    parser.add_argument("--source", default=None, help="index 子命令：要刷新的数据源 id")
    parser.add_argument("--start", type=int, default=None, help="index 子命令：起始公告 id")
    parser.add_argument("--scan", type=int, default=None, help="index 子命令：扫描多少个 id")
    parser.add_argument("--full", action="store_true", help="index 子命令：忽略水位线，重扫全部")
    parser.add_argument("--params", default=None, help="index 子命令：传给适配器的 JSON 参数")
    parser.add_argument(
        "--client",
        action="append",
        default=None,
        metavar="NAME",
        help="mcp-install：目标客户端，可重复或逗号分隔；auto 自动探测、all 全部",
    )
    parser.add_argument(
        "--all",
        dest="install_all",
        action="store_true",
        help="mcp-install：写入当前作用域支持的全部客户端",
    )
    parser.add_argument(
        "--scope",
        choices=["user", "project"],
        default="user",
        help="mcp-install：用户级（默认）或项目级",
    )
    parser.add_argument("--dry-run", action="store_true", help="mcp-install：只显示计划，不写任何文件")
    parser.add_argument("--json", dest="json_output", action="store_true", help="mcp-install / mcp-doctor：输出 JSON")
    parser.add_argument("--data-dir", default=None, help="mcp-install：QualiQuery 数据目录")
    parser.add_argument(
        "--project-dir", default=None, help="mcp-install：项目根目录（project 作用域默认当前目录）"
    )
    parser.add_argument(
        "--no-skill", action="store_true", help="mcp-install：不安装（卸载时不删除）Skill 文件"
    )
    parser.add_argument(
        "--list-clients", action="store_true", help="mcp-install：列出支持与已检测到的客户端"
    )
    parser.add_argument("--uninstall", action="store_true", help="mcp-install：移除 qualiquery 配置与 Skill")
    parser.add_argument("--force", action="store_true", help="mcp-install：重写配置，允许替换冲突的连接方式或异常 env")
    parser.add_argument(
        "--yes", dest="assume_yes", action="store_true", help="mcp-install：跳过确认（非交互命令保留兼容）"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    if sys.platform == "win32" and args.command in {"mcp-doctor", "mcp-install"}:
        # Pipes default to the Windows code page. Keep redirected reports and JSON in UTF-8.
        for stream in (sys.stdout, sys.stderr):
            if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    if args.command == "mcp-doctor":
        from qualiquery.mcp_doctor import run_doctor

        code = run_doctor(as_json=args.json_output)
        if code:
            raise SystemExit(code)
        return
    if args.command == "mcp-install":
        from qualiquery.mcp_install import main_from_args

        code = main_from_args(args)
        if code:
            raise SystemExit(code)
        return
    if args.command == "version":
        print(__version__)
        return
    if args.command == "sources":
        from qualiquery.adapters.registry import all_sources

        for adapter in all_sources():
            desc = adapter.descriptor()
            print(f"{desc.id:<16} {desc.channel:<7} {desc.label}  (ttl={desc.ttl_days}d)")
        return

    if args.command == "cache":
        from qualiquery.core import cache

        print(asyncio.run(cache.stats()))
        return

    if args.command == "maintenance":
        from qualiquery.core.db import init_db
        from qualiquery.core.maintenance import run_maintenance

        async def _maintenance() -> None:
            await init_db()
            print(await run_maintenance())

        asyncio.run(_maintenance())
        return

    if args.command == "index":
        from qualiquery.core.db import init_db
        from qualiquery.core.indexer import index_stats, refresh_source

        source = args.source or "vatsc_batch"

        async def _run() -> None:
            await init_db()
            import json as _json

            extra = _json.loads(args.params) if args.params else None
            stats = await refresh_source(
                source, start=args.start, scan=args.scan, full=args.full, extra_params=extra
            )
            print(stats)
            print(await index_stats())

        asyncio.run(_run())
        return

    if args.command in ("mcp", "mcp-http"):
        from qualiquery.mcp_server import run_http, run_stdio

        if args.command == "mcp-http":
            from qualiquery.core.config import config

            run_http(host=args.host or "127.0.0.1", port=args.port or config.mcp.port)
        else:
            run_stdio()
        return

    import uvicorn

    from qualiquery.core.config import config, validate_runtime_security

    host = args.host or config.system.host
    port = args.port or config.system.port
    if config.system.web_ui:
        shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        print(f"web ui: http://{shown}:{port}")
    validate_runtime_security(host)
    uvicorn.run("qualiquery.main:app", host=host, port=port, reload=args.reload)


if __name__ == "__main__":
    main()
