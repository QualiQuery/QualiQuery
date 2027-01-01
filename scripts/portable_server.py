"""Loopback-only, browser-based Windows portable entry point."""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn
from bundle_ui import has_web_dist

HOST = "127.0.0.1"


def check_web_dist(dist: Path) -> None:
    if not has_web_dist(dist):
        raise FileNotFoundError(f"前端文件不完整，请重新解压整个 ZIP。资源目录为 {dist}")


class PortableServer(uvicorn.Server):
    open_browser: bool

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)
        if not self.started:
            return
        # The embedded MCP listener also configures uvicorn logging during startup.
        logging.getLogger("uvicorn.access").disabled = True
        url = f"http://{HOST}:{sockets[0].getsockname()[1]}/"
        print(f"QualiQuery 已就绪  {url}\n输入 q 并回车退出，也可以按 Ctrl+C。关闭网页不会停止服务。", flush=True)
        if self.open_browser:
            try:
                os.startfile(url)
            except OSError:
                print("无法启动默认浏览器，请复制上方本机地址到浏览器。", flush=True)
        if sys.stdin:
            threading.Thread(target=self.wait_for_quit, daemon=True).start()

    def wait_for_quit(self) -> None:
        # Do not hold sys.stdin's buffered reader lock during Ctrl+C shutdown.
        while line := os.read(sys.stdin.fileno(), 128):
            if line.strip().lower() in {b"q", b"quit", b"exit"}:
                self.should_exit = True
                return


def main() -> None:
    argv = sys.argv[1:]
    cli = bool(argv and not argv[0].startswith("-") and argv[0] != "serve")
    base = Path(sys.executable).resolve().parent
    if cli:
        os.environ.setdefault("QUALIQUERY_HOME", str(base / "portable-data"))
        from qualiquery.main import main as cli_main

        cli_main(argv)
        return

    parser = argparse.ArgumentParser(
        description="QualiQuery Windows 便携版（仅本机）",
        epilog="可用子命令包括 sources、index、mcp、mcp-install、mcp-doctor。查看索引参数请运行 QualiQuery.exe index --help。",
    )
    parser.add_argument("--port", type=int, help="指定本机端口，0 为自动选择")
    parser.add_argument("--no-browser", action="store_true", help="启动后不打开浏览器")
    parser.add_argument("--self-test-xlsx", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv[1:] if argv[:1] == ["serve"] else argv)
    if args.self_test_xlsx:
        # Build check only. Exercise the real lazy import in the unpacked executable.
        from qualiquery.adapters.nrta_radio_tv import parse_roster_xlsx

        records, metadata = parse_roster_xlsx(sys.stdin.buffer.read())
        print(json.dumps({"rows": len(records), "as_of": metadata["as_of"], "columns": metadata["columns"]}))
        return
    dist = Path(sys._MEIPASS) / "web-dist"
    check_web_dist(dist)
    home = base / "portable-data"
    home.mkdir(exist_ok=True)
    os.environ.update(QUALIQUERY_HOME=str(home), QUALIQUERY_WEB_DIST=str(dist), QUALIQUERY_PROFILE="server")
    from qualiquery.core.config import config
    from qualiquery.main import app

    port = config.system.port if args.port is None else args.port
    if not 0 <= port <= 65535:
        parser.error("端口须在 0 到 65535 之间")
    print(f"本机数据目录  {home}", flush=True)
    with socket.socket() as sock:
        try:
            sock.bind((HOST, port))
        except OSError as exc:
            if args.port is not None or getattr(exc, "winerror", None) not in {10048, 10013}:
                raise
            print(f"默认端口 {port} 无法使用，正在选择另一个本机端口。", flush=True)
            sock.bind((HOST, 0))
        server = PortableServer(uvicorn.Config(app, host=HOST, port=sock.getsockname()[1], access_log=False))
        server.open_browser = not args.no_browser
        server.run(sockets=[sock])
        if not server.started:
            raise RuntimeError("服务未就绪，请检查以上启动日志。")


if __name__ == "__main__":
    # PyInstaller ignores PYTHONIOENCODING. Windows redirects pipes and log
    # files through the system code page, which may not support Chinese.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"QualiQuery 启动失败  {exc}", file=sys.stderr, flush=True)
        if not sys.argv[1:] and sys.stdin.isatty():
            input("请确认已完整解压到有写入权限的目录。按回车关闭窗口。")
        raise SystemExit(1) from exc
