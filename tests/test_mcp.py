"""MCP 工具的契约测试（不联网、不起 HTTP 服务）。

覆盖点：
1. 工具注册面（改名即破坏兼容）；
2. 信封结构（schema_version / tool / ok / error.kind）；
3. `quali_entity` 走**进程内**聚合，不依赖本地 HTTP 服务；
4. 验证码大图**不进上下文**（AI 只需要知道"要人工"，不需要 2KB base64）；
5. 批量里单条失败只降级该格。
"""

from __future__ import annotations

import json

import pytest

from qualiquery import mcp_server


def _loads(text: str) -> dict:
    return json.loads(text)


def _assert_envelope(data: dict, tool: str) -> None:
    assert data["schema_version"] == mcp_server.SCHEMA_VERSION
    assert data["tool"] == tool
    assert isinstance(data["ok"], bool)


def test_tools_are_registered():
    names = {tool.name for tool in mcp_server.server._tool_manager.list_tools()}
    assert {
        "quali_entity",
        "quali_query",
        "quali_batch",
        "quali_institutions",
        "quali_sources",
    } <= names


def test_tools_are_annotated_read_only():
    """接生产前必须让客户端知道这些工具是只读的（不会写源站、不会破坏本地数据）。"""
    tools = mcp_server.server._tool_manager.list_tools()
    for tool in tools:
        annotations = getattr(tool, "annotations", None)
        assert annotations is not None, f"{tool.name} 缺少 annotations"
        assert annotations.read_only_hint is True
        assert annotations.destructive_hint is False
        assert annotations.open_world_hint is (tool.name in {"quali_entity", "quali_query", "quali_batch"})


def test_server_json_matches_code():
    """server.json 是给 MCP 目录用的对外契约，工具名/版本必须和代码一致。"""
    import json
    from pathlib import Path

    from qualiquery import __version__

    spec = json.loads(
        (Path(__file__).resolve().parents[1] / "server.json").read_text(encoding="utf-8")
    )
    code_tools = {tool.name for tool in mcp_server.server._tool_manager.list_tools()}
    assert {tool["name"] for tool in spec["tools"]} == code_tools
    parameters = {t.name: set(t.parameters["properties"]) for t in mcp_server.server._tool_manager.list_tools()}
    assert {t["name"]: set(t["input"]) for t in spec["tools"]} == parameters
    assert spec["version"] == __version__
    assert spec["annotations"]["read_only_hint"] is True


@pytest.mark.asyncio
async def test_quali_query_timeout_is_structured(monkeypatch):
    """慢源必须返回结构化 timeout，而不是把客户端挂死。"""
    import asyncio

    async def slow(*args, **kwargs):
        await asyncio.sleep(2)
        return {"ok": True, "records": []}

    monkeypatch.setattr(mcp_server, "quick_query", slow)
    data = _loads(await mcp_server.quali_query("x", timeout_ms=100))
    assert data["ok"] is False
    assert data["error"]["kind"] == "timeout"
    assert "timeout_ms" in data["error"]["hint"]


@pytest.mark.asyncio
async def test_quali_sources_envelope():
    data = _loads(await mcp_server.quali_sources())
    _assert_envelope(data, "quali_sources")
    assert data["ok"] is True
    assert data["count"] == len(data["items"]) > 0
    assert all("id" in item for item in data["items"])


@pytest.mark.asyncio
async def test_quali_institutions_envelope():
    data = _loads(await mcp_server.quali_institutions())
    _assert_envelope(data, "quali_institutions")
    assert data["ok"] is True
    assert data["count"] >= 9
    assert data["categories"]["algorithm"] == "算法备案"


async def test_explicit_empty_scope_never_expands_to_default_sources(monkeypatch):
    async def unexpected(*args, **kwargs):
        pytest.fail("invalid scope must not dispatch")

    monkeypatch.setattr(mcp_server, "quick_query", unexpected)
    monkeypatch.setattr("qualiquery.core.entity.run_entity", unexpected)
    for scope in ([], [" "], ["algorithm", ""]):
        data = _loads(await mcp_server.quali_entity("示例", categories=scope))
        assert data["error"]["kind"] == "bad_request"
    for case in ({"targets": []}, {"targets": [" "]}, {"pairs": []}, {"pairs": [{"channel": "genai"}]}):
        data = _loads(await mcp_server.quali_batch(["示例"], **case))
        assert data["error"]["kind"] == "bad_request"


@pytest.mark.asyncio
async def test_quali_entity_runs_in_process(monkeypatch):
    """不转发 HTTP：打桩 core.entity.run_entity 即可命中。"""
    import qualiquery.core.entity as entity_mod

    captured = {}

    async def fake_run_entity(value, *, format="json", timeout=25.0, **kwargs):
        captured["value"] = value
        captured["format"] = format
        return {
            "ok": True,
            "query": value,
            "resolved": {"kind": "entity_name", "entity_name": value},
            "channels": [
                {
                    "institution": "工信部",
                    "channel": "网站备案",
                    "ok": True,
                    "records_count": 1,
                    "records": [
                        {
                            "category": "icp_beian",
                            "license_no": "京ICP备1号",
                            "status": "unknown",
                            "status_basis": "hit",
                            "related": True,
                            "match_kind": "exact_name",
                            "observed_at": "2026-01-01T00:00:00Z",
                            "confidence": 0.8,
                            "payload": {"very": "large raw object"},
                        }
                    ],
                }
            ],
            "skipped": [],
            "summary": {"total_records": 1},
            "generated_at": "2026-01-01T00:00:00Z",
        }

    monkeypatch.setattr(entity_mod, "run_entity", fake_run_entity)
    monkeypatch.delenv("QUALIQUERY_API_URL", raising=False)
    data = _loads(await mcp_server.quali_entity("某公司"))
    _assert_envelope(data, "quali_entity")
    assert data["ok"] is True
    assert captured["value"] == "某公司"
    assert data["channels"][0]["records"][0]["license_no"] == "京ICP备1号"
    # 给模型解释结论用的依据必须保留；只有大 payload 被剥离。
    record = data["channels"][0]["records"][0]
    assert record["status_basis"] == "hit"
    assert record["related"] is True
    assert record["match_kind"] == "exact_name"
    assert record["observed_at"] == "2026-01-01T00:00:00Z"
    assert "payload" not in record
    assert data["truncated"]["payload_removed_records"] == 1


@pytest.mark.asyncio
async def test_quali_entity_failure_is_structured(monkeypatch):
    import qualiquery.core.entity as entity_mod

    async def boom(value, **kwargs):
        raise RuntimeError("解析失败")

    monkeypatch.setattr(entity_mod, "run_entity", boom)
    monkeypatch.delenv("QUALIQUERY_API_URL", raising=False)
    data = _loads(await mcp_server.quali_entity("x"))
    assert data["ok"] is False
    assert data["error"]["kind"] == "internal"
    assert "解析失败" not in data["error"]["message"]


@pytest.mark.asyncio
async def test_quali_entity_rejects_empty_value():
    data = _loads(await mcp_server.quali_entity("   "))
    assert data["ok"] is False
    assert data["error"]["kind"] == "bad_request"


@pytest.mark.asyncio
async def test_quali_query_hides_captcha_image(monkeypatch):
    """验证码 base64 不能进模型上下文，只留提示。"""

    async def fake_quick(*args, **kwargs):
        return {
            "ok": False,
            "error": {
                "kind": "captcha_required",
                "message": "需要输入验证码",
                "extra": {"ticket": "t", "image": "data:image/jpeg;base64," + "A" * 2000},
            },
        }

    monkeypatch.setattr(mcp_server, "quick_query", fake_quick)
    data = _loads(await mcp_server.quali_query("B1.B2-20235609", institution="miit", channel="vatsc"))
    extra = data["error"]["extra"]
    assert "image" not in extra
    assert extra["image_omitted"] is True
    assert extra["image_bytes"] > 0
    assert data["error"].get("hint")


@pytest.mark.asyncio
async def test_quali_batch_degrades_per_cell(monkeypatch):
    calls = {"n": 0}

    async def flaky(institution, channel, value, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("第一条炸了")
        return {"ok": True, "records": [{"license_no": "L1", "status": "valid"}], "error": None}

    monkeypatch.setattr(mcp_server, "quick_query", flaky)
    data = _loads(
        await mcp_server.quali_batch(["a", "b"], targets=["miit/icp_web"], concurrency=1)
    )
    _assert_envelope(data, "quali_batch")
    summary = data["summary"]
    assert summary["cells"] == 2
    assert summary["partial"] is True
    assert summary["error_cells"] == 1
    assert summary["ok_cells"] == 1


@pytest.mark.asyncio
async def test_quali_batch_rejects_bad_target():
    data = _loads(await mcp_server.quali_batch(["a"], targets=["no-such/thing"]))
    assert data["ok"] is False
    assert data["error"]["kind"] == "bad_request"
