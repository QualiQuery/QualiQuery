"""Desktop sidecar entry point used by PyInstaller."""
from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path

import uvicorn
from bundle_ui import has_web_dist


def resolve_desktop_ui() -> Path:
    """Resolve both the mapped bundle location and Tauri's legacy ../web-dist layout."""
    base = Path(sys.executable).resolve().parent
    configured = os.environ.get("QUALIQUERY_WEB_DIST")
    candidates = [base / "web-dist", base / "_up_" / "web-dist"]
    if configured:
        candidates.insert(0, Path(configured))
    for dist in candidates:
        if has_web_dist(dist):
            return dist.resolve()
    raise FileNotFoundError("找不到完整的桌面前端，请重新安装。已检查 " + "、".join(map(str, candidates)))


def main() -> None:
    # 同一个冻结的 sidecar exe 也充当安装包内的 QualiQuery CLI：
    #   qualiquery-server.exe mcp / mcp-install / mcp-http / version / sources ...
    # Tauri 壳层启动时首参是 `--host`（以 - 开头），仍走原来的服务器分支。
    argv = sys.argv[1:]
    if argv and not argv[0].startswith("-"):
        from qualiquery.main import main as cli_main

        cli_main(argv)
        return

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int)
    parser.add_argument("--browser", choices=("auto", "manual"), help="使用本机浏览器，auto 自动打开，manual 仅打印地址")
    args = parser.parse_args()
    if args.browser:
        if args.host != "127.0.0.1":
            parser.error("浏览器模式只允许 127.0.0.1")
        if not os.environ.get("QUALIQUERY_HOME"):
            if not os.environ.get("APPDATA"):
                parser.error("请设置 QUALIQUERY_HOME 指定数据目录")
            os.environ["QUALIQUERY_HOME"] = str(Path(os.environ["APPDATA"]) / "io.qualiquery.desktop")
        os.environ["QUALIQUERY_PROFILE"] = "desktop"
    if getattr(sys, "frozen", False):
        os.environ["QUALIQUERY_WEB_DIST"] = str(resolve_desktop_ui())
    from qualiquery.main import app

    if args.browser:
        from portable_server import PortableServer

        # Bind first so a busy desktop port cannot redirect the user to a different service.
        with socket.socket() as sock:
            sock.bind((args.host, args.port or 0))
            server = PortableServer(uvicorn.Config(app, host=args.host, port=sock.getsockname()[1], access_log=False))
            server.open_browser = args.browser == "auto"
            server.run(sockets=[sock])
            if not server.started:
                raise RuntimeError("本机服务未能启动，请检查数据目录和端口。")
        return
    uvicorn.run(app, host=args.host, port=17823 if args.port is None else args.port, log_level="info")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
