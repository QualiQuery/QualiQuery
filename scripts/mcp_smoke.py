"""Validate the installed CLI or a frozen sidecar without reading user data."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Thread

EXPECTED = {"quali_entity", "quali_sources", "quali_institutions", "quali_query", "quali_batch"}


def check(command: list[str], home: str) -> None:
    env = dict(os.environ, QUALIQUERY_HOME=home, TEMP=home, TMP=home, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    with subprocess.Popen(
        [*command, "mcp"],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as proc:
        frames: Queue[str] = Queue()

        def read_stdout() -> None:
            for line in proc.stdout:
                frames.put(line)
            frames.put("")

        def send(**frame) -> None:
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", **frame}) + "\n")
            proc.stdin.flush()

        def receive(request_id: int) -> dict:
            try:
                line = frames.get(timeout=90)
            except Empty as exc:
                raise RuntimeError(f"MCP timeout on request {request_id}") from exc
            if not line:
                raise RuntimeError(f"MCP process closed before reply {request_id}")
            reply = json.loads(line)
            if reply.get("id") != request_id or "result" not in reply:
                raise RuntimeError(f"Unexpected MCP reply: {reply}")
            return reply["result"]

        Thread(target=read_stdout, daemon=True).start()
        try:
            send(id=1, method="initialize", params={
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "qualiquery-smoke", "version": "1"},
            })
            info = receive(1)["serverInfo"]
            send(method="notifications/initialized")
            send(id=2, method="tools/list")
            tools = receive(2)["tools"]
            if not EXPECTED.issubset({tool["name"] for tool in tools}):
                raise RuntimeError("Missing required QualiQuery MCP tools")
            if not all((t.get("annotations") or {}).get("readOnlyHint") is True for t in tools):
                raise RuntimeError("Expected read-only tools")
            send(id=3, method="tools/call", params={"name": "quali_institutions", "arguments": {}})
            catalog = json.loads(receive(3)["content"][0]["text"])
            if not catalog.get("items") or not catalog.get("categories", {}).get("algorithm"):
                raise RuntimeError("MCP metadata lookup failed")
            print("MCP OK", info["version"], sorted(t["name"] for t in tools))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if proc.returncode != 0:
            raise RuntimeError(f"MCP process exited with {proc.returncode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sidecar", type=Path)
    args = parser.parse_args()
    command = [str(args.sidecar.resolve())] if args.sidecar else [sys.executable, "-m", "qualiquery.main"]
    # Keep the frozen build's extraction folder on the build volume (see docs/PACKAGING.md).
    build_dir = args.sidecar.resolve().parent if args.sidecar else None
    with TemporaryDirectory(prefix="qq-mcp-smoke-", dir=build_dir) as temp:
        check(command, temp)
