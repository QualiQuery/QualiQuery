"""Desktop sidecar entry point used by PyInstaller."""
from __future__ import annotations

import argparse
import sys

import uvicorn

from qualiquery.main import app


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
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
