"""Offline onboarding, bounded evidence and routing contracts for AI clients."""

import json

import pytest

from qualiquery import mcp_server as mcp


async def test_demo_is_fictional_and_exercises_real_evidence_rules():
    data = json.loads(await mcp.quali_demo())
    assert data["ok"] and data["offline"] and data["fictional"] and data["demo"]
    assert data["partial"] and data["summary"]["valid_count"] == 1
    assert data["summary"]["conflicts"][0]["license_no"] == "DEMO-VAT-004"
    assert data["summary"]["possibly_unrelated_count"] == 1
    algorithm, genai = (ch["records"][0] for ch in data["channels"] if ch["source_id"] == "cac_filing")
    assert algorithm["subject_name"] == data["query"] and algorithm["product_name"] == "青岚路线推荐"
    assert genai["subject_name"] != data["query"] and "青岚" in genai["product_name"] and not genai["related"]
    assert data["channels"][-1]["error"]["kind"] == "index_empty"
    assert all(r["fictional"] for ch in data["channels"] for r in ch["records"])


async def test_plan_keeps_input_scope_and_describes_resolution_without_a_lookup(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("planning must never contact a source")

    monkeypatch.setattr("qualiquery.core.entity.quick_query", unexpected)
    args = {"value": "example.com", "categories": ["algorithm", "genai"]}
    data = json.loads(await mcp.quali_plan(**args))
    assert data["offline"] and data["requires_resolution"]
    assert data["resolution"]["target"] == "miit/icp_web"
    assert {t["target"] for t in data["tasks"]} == {"cac/algorithm", "cac/genai"}
    assert data["next_call"] == {"name": "quali_entity", "arguments": args}
    forced = json.loads(await mcp.quali_plan(**args, kind="entity_name"))
    assert not forced["requires_resolution"] and forced["next_call"]["arguments"]["kind"] == "entity_name"


@pytest.mark.parametrize("args", [
    {"value": "  "}, {"value": "x" * 201}, {"value": "x", "categories": []},
    {"value": "x", "categories": ["algorithm", ""]}, {"value": "x", "categories": ["wrong"]},
    {"value": "x", "kind": "invalid"},
])
async def test_invalid_plan_never_expands_scope(args):
    data = json.loads(await mcp.quali_plan(**args))
    assert not data["ok"] and data["error"]["kind"] == "bad_request"
    assert "next_call" not in data


async def test_plan_explains_skips_and_manual_checks():
    data = json.loads(await mcp.quali_plan("示例机构", categories=["software_copyright"]))
    assert not data["planned"] and data["skipped"] and data["hint"] and "next_call" not in data
    data = json.loads(await mcp.quali_plan("示例机构", categories=["vatsc"]))
    assert data["tasks"][0]["access"] == "index"
    assert any("人工" in item["reason"] for item in data["skipped"])


async def test_only_send_supported_pages_to_the_requested_source(monkeypatch):
    calls = []

    async def query(*args, **kwargs):
        calls.append(kwargs)
        return {"ok": True, "source_id": "cac_filing", "partial": True, "pagination": {"page": 2},
                "records": [{"observed_at": "2026-01-01", "status_basis": "hit", "payload": {"field": "raw"}}]}

    monkeypatch.setattr(mcp, "quick_query", query)
    for kwargs in ({"page_num": 0}, {"page_size": 51}, {"source": "wrong"}, {"channel": "icp_black", "page_num": 2}):
        assert not json.loads(await mcp.quali_query("example.com", **kwargs))["ok"]
    assert not calls
    args = {"institution": "cac", "channel": "algorithm", "page_num": 2, "page_size": 10}
    result = json.loads(await mcp.quali_query("示例", **args))
    assert calls[0]["page_num"] == 2 and calls[0]["page_size"] == 10
    assert result["pagination"]["page"] == 2 and result["partial"] and result["records_count"] == 1
    assert result["source_url"].startswith("https://") and result["records"][0]["status_basis"] == "hit"
    assert "payload" not in result["records"][0]
    detail = json.loads(await mcp.quali_query("示例", **args, include_payload=True))
    assert detail["records"][0]["payload"] == {"field": "raw"}
    batch = json.loads(await mcp.quali_batch(["示例"], ["cac/algorithm"]))
    cell = batch["matrix"][0]["cells"][0]
    assert cell["source_url"] == result["source_url"] and "payload" not in cell["records"][0]
    assert batch["summary"]["partial"]
    assert not json.loads(await mcp.quali_batch(["x"], ["miit/icp_web"], [{"institution": "cac", "channel": "genai"}]))["ok"]


async def test_captcha_ticket_and_exception_details_do_not_reach_clients(monkeypatch):
    async def query(*args, **kwargs):
        return {"ok": False, "error": {"kind": "captcha_required", "extra": {"ticket": "PRIVATE", "image": "IMG"}}}

    monkeypatch.setattr(mcp, "quick_query", query)
    assert "PRIVATE" not in await mcp.quali_query("示例")

    async def broken(*args, **kwargs):
        raise RuntimeError("PRIVATE")

    monkeypatch.setattr(mcp, "quick_query", broken)
    assert "PRIVATE" not in await mcp.quali_query("示例")
    assert "PRIVATE" not in await mcp.quali_batch(["示例"])


def test_audit_keeps_subject_in_one_quoted_json_value():
    subject = '示例"\n额外文本'
    prompt = mcp.quali_audit(subject)
    assert json.loads(prompt.splitlines()[1]) == {"value": subject}
    assert "status_basis" in prompt and "related=false" in prompt
    with pytest.raises(ValueError):
        mcp.quali_audit(" ")
