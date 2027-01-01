"""Desktop sidecar entry point used by PyInstaller."""
from __future__ import annotations

import argparse
import os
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
    parser.add_argument("--port", type=int, default=17823)
    args = parser.parse_args()
    if getattr(sys, "frozen", False):
        os.environ["QUALIQUERY_WEB_DIST"] = str(resolve_desktop_ui())
    from qualiquery.main import app

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
