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

EXPECTED = {"quali_demo", "quali_plan", "quali_entity", "quali_sources", "quali_institutions", "quali_query", "quali_batch"}


def check(command: list[str], home: str, *, legacy: bool = False, temp_dir: str | None = None) -> None:
    temp = temp_dir or home
    env = dict(os.environ, QUALIQUERY_HOME=home, TEMP=temp, TMP=temp, TMPDIR=temp,
               PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    for key in ("QUALIQUERY_API_URL", "QUALIQUERY_API_TOKEN"):
        env.pop(key, None)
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
            required = EXPECTED
            if legacy:
                if info["version"] != "0.1.5":
                    raise RuntimeError("Legacy verification is only for the original 0.1.5 installer")
                required = EXPECTED - {"quali_demo", "quali_plan"}
            if not required.issubset({tool["name"] for tool in tools}):
                raise RuntimeError("Missing required QualiQuery MCP tools")
            if not all((t.get("annotations") or {}).get("readOnlyHint") is True for t in tools):
                raise RuntimeError("Expected read-only tools")
            send(id=3, method="tools/call", params={"name": "quali_institutions", "arguments": {}})
            catalog = json.loads(receive(3)["content"][0]["text"])
            if not catalog.get("items") or not catalog.get("categories", {}).get("algorithm"):
                raise RuntimeError("MCP metadata lookup failed")
            if not legacy:
                check_ai_contract(send, receive, tools)
            print("MCP OK", info["version"], sorted(t["name"] for t in tools))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if proc.returncode != 0:
            raise RuntimeError(f"MCP process exited with {proc.returncode}")


def check_ai_contract(send, receive, tools):
    if not all({"ok", "schema_version", "tool"} <= set(t["outputSchema"]["required"]) for t in tools):
        raise RuntimeError("Missing MCP result schema")

    def call(index, name, arguments, *, error=False):
        send(id=index, method="tools/call", params={"name": name, "arguments": arguments})
        result = receive(index)
        data = json.loads(result["content"][0]["text"])
        if data != result.get("structuredContent") or bool(result.get("isError")) != error or data["ok"] == error:
            raise RuntimeError(f"Incorrect structured result for {name}")
        return data

    demo = call(4, "quali_demo", {})
    if not demo["fictional"] or demo["summary"]["valid_count"] != 1:
        raise RuntimeError("Incorrect offline example")
    args = {"value": "示例机构", "categories": ["radio_tv_production"]}
    plan = call(5, "quali_plan", args)
    if plan["next_call"] != {"name": "quali_entity", "arguments": args}:
        raise RuntimeError("Scope changed between preview and lookup")
    detail = call(6, "quali_entity", args)
    if detail["channels"][0]["error"]["kind"] != "index_empty":
        raise RuntimeError("An empty local index must not be interpreted as an empty result")
    call(7, "quali_plan", {"value": "示例", "categories": []}, error=True)
    send(id=8, method="prompts/list")
    if "quali_audit" not in {p["name"] for p in receive(8)["prompts"]}:
        raise RuntimeError("Missing audit prompt")
    send(id=9, method="prompts/get", params={"name": "quali_audit", "arguments": {"value": "示例机构"}})
    if "示例机构" not in receive(9)["messages"][0]["content"]["text"]:
        raise RuntimeError("Audit prompt did not preserve subject")
    send(id=10, method="resources/list")
    if "qualiquery://guide" not in {r["uri"] for r in receive(10)["resources"]}:
        raise RuntimeError("Missing evidence guide")
    send(id=11, method="resources/read", params={"uri": "qualiquery://guide"})
    if "status_basis" not in receive(11)["contents"][0]["text"]:
        raise RuntimeError("Incomplete evidence guide")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sidecar", type=Path)
    parser.add_argument("--check-no-temp", action="store_true", help="Check frozen startup with unusable TEMP and TMP")
    parser.add_argument("--legacy-015", action="store_true", help="Test the published 0.1.5 installer")
    args = parser.parse_args()
    command = [str(args.sidecar.resolve())] if args.sidecar else [sys.executable, "-m", "qualiquery.main"]
    if args.check_no_temp and not args.sidecar:
        parser.error("--check-no-temp requires --sidecar")
    build_dir = args.sidecar.resolve().parent if args.sidecar else None
    with TemporaryDirectory(prefix="qq-mcp-smoke-", dir=build_dir) as temp:
        if args.check_no_temp:
            # A file cannot host an extraction directory, even on a privileged runner.
            blocked = Path(temp) / "not-a-directory"
            blocked.touch()
            result = subprocess.run(
                [*command, "version"], cwd=temp, timeout=30, check=True, capture_output=True,
                env=dict(os.environ, QUALIQUERY_HOME=temp, TEMP=str(blocked), TMP=str(blocked), TMPDIR=str(blocked)),
            )
            print("Desktop startup without writable TEMP OK", result.stdout.decode("utf-8").strip())
        check(command, temp, legacy=args.legacy_015, temp_dir=str(blocked) if args.check_no_temp else temp)
