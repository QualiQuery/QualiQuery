"""Run with the wheel environment's Python after installing qualiquery[mcp]."""

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import sysconfig
import time
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

HOST = "127.0.0.1"
EXPECTED = {"quali_demo", "quali_plan", "quali_entity", "quali_query", "quali_batch", "quali_institutions", "quali_sources"}


def ports() -> tuple[int, int]:
    # Hold both sockets at once so the OS cannot hand out the same port twice.
    with socket.socket() as web, socket.socket() as mcp:
        web.bind((HOST, 0))
        mcp.bind((HOST, 0))
        return web.getsockname()[1], mcp.getsockname()[1]


def check_web(proc: subprocess.Popen, port: int, mcp_url: str, root: Path, version: str) -> None:
    with httpx.Client(base_url=f"http://{HOST}:{port}", timeout=5, trust_env=False) as client:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"qualiquery serve exited with code {proc.returncode}")
            try:
                health = client.get("/api/health", timeout=1).raise_for_status().json()
                break
            except (httpx.ConnectError, httpx.TimeoutException):
                time.sleep(0.2)
        else:
            raise TimeoutError("Web server not ready after 60 seconds")
        if health["status"] != "ok" or health["version"] != version or health["sources"] < 1:
            raise RuntimeError(f"Unexpected health response {health}")
        status = client.get("/api/config").raise_for_status().json()["mcp_http"]
        if not status["running"] or status["url"] != mcp_url:
            raise RuntimeError(f"Embedded MCP failed to start {status}")

        def asset(path: str) -> bytes:
            data = client.get("/" + path).raise_for_status().content
            if not data or data != (root / path).read_bytes():
                raise RuntimeError(f"Served asset differs from the installed wheel at {path}")
            return data

        page = asset("index.html")
        for route in ("/", "/demo"):
            if client.get(route).raise_for_status().content != page:
                raise RuntimeError(f"Missing packaged application at {route}")
        entry = re.search(rb'<script[^>]+src="/(assets/[^"]+\.js)"', page)
        if not entry or b'id="app"' not in page:
            raise RuntimeError("Compiled application entry point missing")
        script = asset(entry[1].decode())
        demo = re.search(rb'DemoPage-[\w-]+\.js', script)
        if not demo or b"/demo" not in script or b"DEMO-AI-003" not in asset("assets/" + demo[0].decode()):
            raise RuntimeError("Missing offline demo route, JavaScript or example records")
        plan = client.get("/api/entity/plan", params={
            "value": "示例机构", "categories": "radio_tv_production",
        }).raise_for_status().json()
        if plan["planned"] != 1 or len(plan["tasks"]) != 1 or "广电" not in plan["tasks"][0]["institution"]:
            raise RuntimeError(f"Unexpected category-scoped plan {plan['tasks']}")


async def check_mcp(url: str) -> None:
    async with asyncio.timeout(30), streamable_http_client(url) as streams:
        async with ClientSession(*streams[:2]) as session:
            await session.initialize()
            tools = await session.list_tools()
            missing = EXPECTED - {tool.name for tool in tools.tools}
            if missing:
                raise RuntimeError(f"Missing MCP tools {sorted(missing)}")
            result = await session.call_tool("quali_institutions", {})
            if result.is_error or not result.content:
                raise RuntimeError(f"quali_institutions failed {result}")
            catalog = json.loads(result.content[0].text)
            demo = await session.call_tool("quali_demo", {})
            if result.structured_content != catalog or not demo.structured_content["fictional"]:
                raise RuntimeError("MCP structured content is missing or diverges from text")
            plan = await session.call_tool("quali_plan", {"value": "示例机构", "categories": ["algorithm"]})
            if plan.is_error or plan.structured_content["tasks"][0]["target"] != "cac/algorithm":
                raise RuntimeError("MCP did not honor the requested scope")
            if not catalog["ok"] or not catalog["items"] or not catalog["categories"].get("radio_tv_production"):
                raise RuntimeError("MCP returned an incomplete institution catalog")


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # pip's Windows console launcher starts a separate Python interpreter.
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def main() -> None:
    dist = distribution("qualiquery")
    root = Path(dist.locate_file("qualiquery/web_dist")).resolve()
    if not root.is_relative_to(Path(sys.prefix).resolve()) or not (root / "index.html").is_file():
        raise RuntimeError("Install a wheel containing the compiled UI in the current Python environment")
    cli = Path(sysconfig.get_path("scripts")) / ("qualiquery.exe" if os.name == "nt" else "qualiquery")
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = HOST
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QUALIQUERY_", "PYTHON"))}
    with TemporaryDirectory(prefix="qq-serve-") as temp:
        home = Path(temp).resolve()
        if home.is_relative_to(Path(__file__).resolve().parents[1]):
            raise RuntimeError("Choose a temporary directory outside the checkout")
        web_port, mcp_port = ports()
        mcp_url = f"http://{HOST}:{mcp_port}/mcp"
        (home / "config.yml").write_text(f"mcp:\n  enable: true\n  port: {mcp_port}\n", encoding="utf-8")
        env.update(QUALIQUERY_HOME=str(home), PYTHONNOUSERSITE="1", PYTHONUTF8="1")
        with subprocess.Popen(
            [str(cli), "serve", "--host", HOST, "--port", str(web_port)],
            cwd=home, env=env, stdin=subprocess.DEVNULL,
        ) as proc:
            try:
                check_web(proc, web_port, mcp_url, root, dist.version)
                if not (home / "data" / "qualiquery.db").is_file():
                    raise RuntimeError("Server did not initialize the isolated database")
                asyncio.run(check_mcp(mcp_url))
            finally:
                stop(proc)
        for port in (web_port, mcp_port):
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex((HOST, port)) == 0:
                    raise RuntimeError(f"Server still listening after shutdown on port {port}")
    print(f"QualiQuery {dist.version} wheel passed UI, demo, health, scoped plan and MCP HTTP checks")


if __name__ == "__main__":
    main()
