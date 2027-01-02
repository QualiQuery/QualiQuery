"""Exercise both MCP entity paths without a running API or external data."""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI

from qualiquery import mcp_server as mcp
from qualiquery.api import routes_entity
from qualiquery.core import entity


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.delenv("QUALIQUERY_API_URL", raising=False)
    monkeypatch.delenv("QUALIQUERY_API_TOKEN", raising=False)

    async def unexpected(*args, **kwargs):
        pytest.fail("unexpected local query")

    monkeypatch.setattr(entity, "run_entity", unexpected)


def remote(monkeypatch, transport):
    monkeypatch.setenv("QUALIQUERY_API_URL", "https://test.invalid/base/")
    monkeypatch.setenv("QUALIQUERY_API_TOKEN", "fake-bearer")
    client = httpx.AsyncClient

    def create(**kwargs):
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        return client(transport=transport, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", create)


async def test_post_through_real_route_keeps_scope_and_authorization(monkeypatch):
    app = FastAPI()
    app.include_router(routes_entity.router, prefix="/base/api")
    captured = {}

    async def query(value, **kwargs):
        captured.clear()
        captured.update(value=value, **kwargs)
        return {"ok": True, "summary": {}, "channels": [], "history_id": 2, "schema_version": 9, "tool": "other"}

    @app.middleware("http")
    async def check(request, call_next):
        assert request.headers["Authorization"] == "Bearer fake-bearer"
        return await call_next(request)

    app.dependency_overrides[routes_entity.require_auth] = lambda: "test-user"
    monkeypatch.setattr(routes_entity, "run_entity", query)
    remote(monkeypatch, httpx.ASGITransport(app=app))
    options = {"kind": "entity_name", "categories": ["algorithm"], "mode": "force_refresh", "format": "md"}
    data = json.loads(await mcp.quali_entity("example.invalid", timeout_ms=2000, **options))
    assert captured == dict(value="example.invalid", timeout=2, total_timeout=2, **options)
    assert data["ok"] and data["history_id"] == 2 and data["evidence_source"] == "remote"
    assert data["schema_version"] == mcp.SCHEMA_VERSION and data["tool"] == "quali_entity"
    assert data["outcome"] == "no_applicable_channels" and "未取得有效观测" in data["markdown"]
    await mcp.quali_entity("example.invalid")
    assert "categories" not in captured and "kind" not in captured


@pytest.mark.parametrize(("response", "kind"), [
    (httpx.Response(401, text="PRIVATE"), "unauthorized"),
    (httpx.Response(403, text="PRIVATE"), "unauthorized"),
    (httpx.Response(404), "endpoint_missing"),
    (httpx.Response(422), "bad_request"),
    (httpx.Response(500, json={"error": {"message": "PRIVATE"}}), "http_error"),
    (httpx.Response(302, headers={"Location": "https://other.invalid/"}), "http_error"),
    (httpx.Response(200, text="PRIVATE"), "bad_response"),
    (httpx.Response(200, json={"ok": False, "error": {"kind": "timeout", "message": "PRIVATE"}}), "timeout"),
    (httpx.Response(200, json={"ok": True, "channels": [None], "summary": {}}), "bad_response"),
    (httpx.Response(200, json={}), "bad_response"),
    (httpx.ConnectError("PRIVATE"), "service_unavailable"),
    (httpx.ReadTimeout("PRIVATE"), "timeout"),
    (httpx.ReadError("PRIVATE"), "transport_error"),
])
async def test_remote_error_stays_remote_and_private(monkeypatch, response, kind):
    def handler(request):
        if isinstance(response, Exception):
            raise response
        return response

    remote(monkeypatch, httpx.MockTransport(handler))
    text = await mcp.quali_entity("示例")
    assert not any(x in text for x in ("PRIVATE", "fake-bearer", "test.invalid"))
    data = json.loads(text)
    assert not data["ok"] and data["evidence_source"] == "remote" and data["error"]["kind"] == kind
    if isinstance(response, httpx.Response) and not response.is_success:
        assert data["error"]["http_status"] == response.status_code


async def test_remote_cac_supports_old_and_new_reports_before_dropping_payload(monkeypatch):
    records = [
        {"scope": "旧 · 产品", "payload": {"_path": "bc", "subjectName": "旧", "serviceName": "产品", "raw": "PRIVATE"}},
        {"scope": "新 · 模型", "subject_name": "新", "product_name": "模型"},
        {"scope": "仅供 · 展示"},
        {"subject_name": "现名", "payload": {"_path": "bc", "subjectName": "旧名", "serviceName": "业务"}},
    ]
    channel = {"ok": True, "source_id": "cac_filing", "records": records}
    response = httpx.Response(200, json={"ok": True, "channels": [channel], "summary": {}})
    remote(monkeypatch, httpx.MockTransport(lambda _: response))
    text = await mcp.quali_entity("示例")
    assert "PRIVATE" not in text
    assert json.loads(text)["channels"][0]["records"] == [
        {"scope": "旧 · 产品", "subject_name": "旧", "product_name": "产品"}, *records[1:3],
        {"subject_name": "现名", "product_name": "业务"},
    ]


async def test_remote_deadline_closes_client_and_never_retries_locally(monkeypatch):
    closed = []

    class SlowService(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            assert request.headers["Authorization"] == "Bearer fake-bearer"
            await asyncio.sleep(10)
            pytest.fail("missing overall deadline")

        async def aclose(self):
            closed.append(True)

    remote(monkeypatch, SlowService())
    monkeypatch.setenv("QUALIQUERY_API_URL", "http://127.0.0.1:8000")
    data = json.loads(await mcp.quali_entity("示例", timeout_ms=1000))
    assert not data["ok"] and data["error"]["kind"] == "timeout"
    assert closed == [True]


@pytest.mark.parametrize("base", [
    "ftp://example.invalid", "http://example.invalid", "https://user:pass@example.invalid",
    "https://example.invalid/?k=private", "https://example.invalid/#fragment", "https://[::1",
])
async def test_bad_address_or_plaintext_token_never_dispatches(monkeypatch, base):
    remote(monkeypatch, httpx.MockTransport(lambda _: pytest.fail("unexpected HTTP")))
    monkeypatch.setenv("QUALIQUERY_API_URL", base)
    data = json.loads(await mcp.quali_entity("示例"))
    assert not data["ok"] and data["error"]["kind"] == "bad_config"


@pytest.mark.parametrize(("channels", "outcome"), [
    ([], "no_applicable_channels"),
    ([{"ok": True}], "complete"),
    ([{"ok": True, "partial": True}], "partial"),
    ([{"ok": True}, {"ok": False}], "partial"),
    ([{"ok": False}], "all_failed"),
])
async def test_completed_report_distinguishes_coverage(monkeypatch, channels, outcome):
    async def query(*args, **kwargs):
        return {"ok": True, "channels": channels, "summary": {}}

    monkeypatch.setattr(entity, "run_entity", query)
    data = json.loads(await mcp.quali_entity("示例"))
    assert data["ok"] and data["outcome"] == outcome and data["evidence_source"] == "local"
    assert data["partial"] == (outcome != "complete") == bool(data.get("hint"))


async def test_report_evidence_and_markdown_respect_record_limits(monkeypatch):
    async def query(*args, **kwargs):
        base = {"institution": "某机构", "channel": "示例", "ok": True}
        return {
            "ok": True, "summary": {"total_records": 1}, "observation_ids": {"demo": "o1"},
            "channels": [
                dict(base, source_id="vatsc_batch", adapter_version="v1", records=[{
                    "license_no": "证号示例", "uscc": "主体代码", "snapshot_as_of": "2026-01-01",
                    "observed_at": "2026-02-01", "stale": True, "payload": {"raw": "PRIVATE"},
                }]),
                dict(base, source_id="miit_icp", cached=True),
                dict(base, source_id="miit_icp", cached=False),
                dict(base, ok=False, hint="PRIVATE", error={"kind": "adapter_error", "message": "PRIVATE",
                                                            "extra": {"token": "PRIVATE"}}),
            ],
            "markdown": "PRIVATE",
        }

    monkeypatch.setattr(entity, "run_entity", query)
    text = await mcp.quali_entity("示例", format="md")
    assert "PRIVATE" not in text
    data = json.loads(text)
    assert data["observation_ids"] == {"demo": "o1"}
    assert [ch["evidence_source"] for ch in data["channels"][:3]] == ["index", "cache", "live"]
    index = data["channels"][0]
    assert index["adapter_version"] == "v1" and index["source_url"] == entity.SOURCE_HOMEPAGES["vatsc_batch"]
    row = index["records"][0]
    assert row["uscc"] == "主体代码" and row["stale"] and row["snapshot_as_of"] == "2026-01-01"
    hidden = json.loads(await mcp.quali_entity("示例", format="md", include_records=False))
    assert hidden["channels"][0]["records_omitted"] == 1
    assert "证号示例" not in hidden["markdown"] and "省略 1 条" in hidden["markdown"]
    assert "没有查到任何" not in hidden["markdown"]


@pytest.mark.parametrize("transport", ["stdio", "http"])
def test_standalone_db_cleanup_occurs_on_serving_loop_even_on_cancellation(monkeypatch, transport):
    actions = []

    async def init():
        actions.append(("init", asyncio.get_running_loop()))

    async def close():
        actions.append(("close", asyncio.get_running_loop()))

    async def run(**kwargs):
        actions.append(("run", asyncio.get_running_loop()))
        assert kwargs == ({"host": "127.0.0.1", "port": 3456, "streamable_http_path": "/test"} if transport == "http" else {})
        raise asyncio.CancelledError

    monkeypatch.setattr(mcp, "init_db", init)
    monkeypatch.setattr(mcp, "dispose_db", close)
    monkeypatch.setattr(mcp.server, "run_stdio_async", run)
    monkeypatch.setattr(mcp.server, "run_streamable_http_async", run)
    with pytest.raises(asyncio.CancelledError):
        if transport == "stdio":
            mcp.run_stdio()
        else:
            mcp.run_http(port=3456, path="/test")
    assert [action for action, _ in actions] == ["init", "run", "close"]
    assert len({loop for _, loop in actions}) == 1
