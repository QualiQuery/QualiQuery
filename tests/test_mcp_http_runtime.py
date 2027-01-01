"""内嵌 MCP HTTP 的默认配置、生命周期与 /api/config 开关联动。"""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import httpx
import pytest
import yaml

from qualiquery.core.config import AppConfig, ConfigStore
from qualiquery.core.mcp_http_runtime import McpHttpRuntime

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def test_mcp_http_is_enabled_by_default_in_model_and_example():
    cfg = AppConfig()
    assert cfg.mcp.enable is True
    assert cfg.mcp.port == 16182
    raw = yaml.safe_load((ROOT / "config.example.yml").read_text(encoding="utf-8"))
    assert raw["mcp"] == {"enable": True, "port": 16182}


def test_new_config_file_stores_mcp_enabled(tmp_path):
    ConfigStore(home=tmp_path)
    raw = yaml.safe_load((tmp_path / "config.yml").read_text(encoding="utf-8"))
    assert raw["mcp"]["enable"] is True
    assert raw["mcp"]["port"] == 16182


@pytest.mark.asyncio
async def test_runtime_starts_stops_and_restarts_on_loopback():
    port = _free_port()
    runtime = McpHttpRuntime()
    try:
        await runtime.apply(True, port)
        status = runtime.status()
        assert status["running"] is True
        assert status["host"] == "127.0.0.1"
        assert status["port"] == port
        assert status["url"] == f"http://127.0.0.1:{port}/mcp"
        assert status["error"] is None

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "qualiquery-test", "version": "0"},
            },
        }
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                status["url"],
                json=payload,
                headers={"Accept": "application/json, text/event-stream"},
            )
        assert response.status_code == 200
        assert '"serverInfo"' in response.text or '"serverInfo"' in response.text.replace(" ", "")

        # 相同配置重复 apply 不重启进程/任务（幂等）
        task = runtime._task
        await runtime.apply(True, port)
        assert runtime._task is task

        # 端口变化 → 旧端口释放，新端口可用
        new_port = _free_port()
        while new_port == port:
            new_port = _free_port()
        await runtime.apply(True, new_port)
        assert runtime.status()["running"] is True
        assert runtime.status()["port"] == new_port
        probe = socket.socket()
        probe.settimeout(0.8)
        try:
            assert probe.connect_ex(("127.0.0.1", port)) != 0
        finally:
            probe.close()
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                runtime.status()["url"],
                json=payload,
                headers={"Accept": "application/json, text/event-stream"},
            )
        assert response.status_code == 200

        # 关闭后端口不再提供服务
        await runtime.apply(False, new_port)
        assert runtime.status()["running"] is False
        assert runtime.status()["port"] is None
        probe = socket.socket()
        probe.settimeout(0.8)
        try:
            assert probe.connect_ex(("127.0.0.1", new_port)) != 0
        finally:
            probe.close()
    finally:
        await runtime.stop()


@pytest.mark.asyncio
async def test_runtime_port_conflict_is_recorded_without_crashing():
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen(1)
    port = holder.getsockname()[1]
    runtime = McpHttpRuntime()
    try:
        await runtime.apply(True, port)
        status = runtime.status()
        assert status["running"] is False
        assert status["port"] is None
        assert status["error"] and "无法监听" in status["error"]
    finally:
        await runtime.stop()
        holder.close()


@pytest.mark.asyncio
async def test_put_config_applies_mcp_switch_without_restart(monkeypatch, tmp_path):
    from qualiquery.api import routes_meta
    from qualiquery.api.schemas import ConfigUpdate

    store = ConfigStore(home=tmp_path)
    calls: list[tuple[bool, int]] = []

    class FakeRuntime:
        async def apply(self, enabled: bool, port: int) -> None:
            calls.append((enabled, port))

        async def stop(self) -> None:
            return None

        def status(self):
            return {"running": False, "host": "127.0.0.1", "port": None, "path": "/mcp", "url": None, "error": None}

    monkeypatch.setattr(routes_meta, "store", store)
    monkeypatch.setattr(routes_meta, "mcp_http_runtime", FakeRuntime())
    monkeypatch.setattr(routes_meta, "reload_config", lambda: store.cfg)
    monkeypatch.setattr(routes_meta.limiter, "configure_global", lambda _n: None)

    result = await routes_meta.put_config(
        ConfigUpdate(config={"mcp": {"enable": False, "port": 16201}}),
        None,
    )
    assert result["ok"] is True
    assert result["restart_required"] is False
    assert result["mcp_http"]["running"] is False
    assert calls == [(False, 16201)]
    raw = yaml.safe_load((tmp_path / "config.yml").read_text(encoding="utf-8"))
    assert raw["mcp"] == {"enable": False, "port": 16201}

    result = await routes_meta.put_config(
        ConfigUpdate(config={"mcp": {"enable": True, "port": 16202}}),
        None,
    )
    assert result["ok"] is True
    assert result["restart_required"] is False
    assert calls[-1] == (True, 16202)
    raw = yaml.safe_load((tmp_path / "config.yml").read_text(encoding="utf-8"))
    assert raw["mcp"] == {"enable": True, "port": 16202}


def test_get_config_exposes_mcp_http_status(monkeypatch, tmp_path):
    from qualiquery.api import routes_meta

    store = ConfigStore(home=tmp_path)
    monkeypatch.setattr(routes_meta, "store", store)
    payload = asyncio.run(routes_meta.get_config(None))
    assert "mcp_http" in payload
    assert set(payload["mcp_http"]) >= {"running", "host", "port", "path", "url", "error"}
    assert payload["mcp_http"]["host"] == "127.0.0.1"
    assert payload["mcp_http"]["path"] == "/mcp"
    assert "mcp" in payload["editable"]
