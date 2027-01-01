"""Build and recreate a disposable local Docker deployment. No real lookups."""

import json
import re
import subprocess
import time
import tomllib
import uuid
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
HTTP = build_opener(ProxyHandler({}))

# Write a fictional history row using the installed application's database layer.
SEED = """
import asyncio, os, sys
import mcp, openpyxl
from qualiquery.core.config import store
from qualiquery.core.db import add_history, dispose_db, session_scope

async def seed():
    assert os.geteuid() != 0 and store.home.as_posix() == "/data"
    async with session_scope() as session:
        await add_history(session, type_="demo", keyword=sys.argv[1], count=0, payload={})
    await dispose_db()

asyncio.run(seed())
"""


def docker(*args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", *args],
        check=True,
        cwd=ROOT,
        encoding="utf-8",
        stdout=subprocess.PIPE if capture else None,
    )
    return (result.stdout or "").strip()


def compose_environment() -> list[str]:
    config = docker("compose", "-f", "docker-compose.yml", "config", "--format", "json", capture=True)
    service = json.loads(config)["services"]["qualiquery"]
    (port,) = service["ports"]
    (volume,) = service["volumes"]
    if port.get("host_ip") != "127.0.0.1" or port["target"] != 8000 or str(port["published"]) != "8000":
        raise RuntimeError("Compose must publish only 127.0.0.1:8000")
    if volume["type"] != "volume" or volume["target"] != "/data" or not volume.get("source"):
        raise RuntimeError("Compose requires a named volume for /data")
    return [f"--env={key}={value}" for key, value in service["environment"].items()]


@contextmanager
def running(image: str, volume: str, environment: list[str]):
    container = docker(
        "create",
        "--publish=127.0.0.1::8000",
        f"--mount=type=volume,src={volume},dst=/data",
        "--health-interval=2s",
        "--health-start-period=5s",
        *environment,
        image,
        capture=True,
    )
    try:
        docker("start", container)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            (info,) = json.loads(docker("inspect", container, capture=True))
            state = info["State"]
            if not state["Running"]:
                raise RuntimeError(f"Container exited with code {state['ExitCode']}")
            if state["Health"]["Status"] == "healthy":
                (binding,) = info["NetworkSettings"]["Ports"]["8000/tcp"]
                if binding["HostIp"] != "127.0.0.1":
                    raise RuntimeError("Unexpected public port binding")
                yield container, f"http://127.0.0.1:{binding['HostPort']}"
                return
            time.sleep(1)
        raise TimeoutError(f"Container failed health check: {state['Health']}")
    except Exception:
        docker("logs", "--tail", "80", container)
        raise
    finally:
        docker("rm", "--force", container)


def get(url: str) -> bytes:
    with HTTP.open(url, timeout=10) as response:
        return response.read()


def check_web(base: str) -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    health = json.loads(get(base + "/api/health"))
    if health["status"] != "ok" or health["version"] != version or health["sources"] <= 0:
        raise RuntimeError(f"Unexpected health response: {health}")
    if json.loads(get(base + "/api/profile"))["profile"] != "server":
        raise RuntimeError("Expected server profile")
    html = get(base + "/")
    script = re.search(rb'<script[^>]+src="(/assets/[^"]+\.js)"', html)
    if not script or b'id="app"' not in html or get(base + "/entity") != html:
        raise RuntimeError("Compiled Web UI or SPA fallback missing")
    js = get(base + script[1].decode())
    if not js or js.lstrip().startswith(b"<"):
        raise RuntimeError("Missing Web UI JavaScript")


def main() -> None:
    environment = compose_environment()
    run_id = uuid.uuid4().hex
    image = f"qualiquery-smoke:{run_id}"
    with ExitStack() as cleanup:
        docker("build", "--tag", image, ".")
        cleanup.callback(docker, "image", "rm", image)
        volume = docker("volume", "create", f"qualiquery-smoke-{run_id}", capture=True)
        cleanup.callback(docker, "volume", "rm", volume)
        with running(image, volume, environment) as (container, base):
            check_web(base)
            docker("exec", container, "python", "-c", SEED, run_id)
        with running(image, volume, environment) as (_, base):
            history = json.loads(get(base + "/api/history"))
            if not any(row["keyword"] == run_id for row in history["items"]):
                raise RuntimeError("SQLite history missing after container replacement")
    print("Docker smoke passed: healthy server, packaged UI, non-root, MCP, XLSX and persisted history")


if __name__ == "__main__":
    main()
