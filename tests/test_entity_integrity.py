"""离线回归，用合成主体核对查询范围、证据依据以及归档一致性。"""
import asyncio
import json

import pytest

from qualiquery import mcp_server
from qualiquery.core import entity
from qualiquery.core.config import config
from qualiquery.core.institutions import INSTITUTIONS
from qualiquery.core.normalize import TargetKind, name_hash
from qualiquery.core.serializers import entity_to_dict


@pytest.fixture(autouse=True)
def no_local_history(monkeypatch):
    monkeypatch.setattr(config.history, "save_query_history", False)


def record(name, **fields):
    return {"scope": name, "status": "valid", "status_basis": "source", "category": "algorithm", **fields}


def test_match_requires_identity():
    rows = [record("青岚"), record("北岸"), record("东岭 · 青岚商城", payload={"subjectName": "东岭"}),
            record("华青岚科技"), record("青岚", payload={"unitName": "北岸"})]
    channels = [{"records": rows, "ok": True}]
    entity._mark_related(channels, "青岚")
    assert [r["related"] for r in rows] == [True, False, False, False, False]
    summary = entity._summary(channels)
    assert summary["valid_count"] == summary["valid_by_basis"]["verified"] == 1
    assert summary["possibly_unrelated_count"] == 4
    assert summary["total_records"] == 5


def test_credit_code_and_name_hash_are_distinct():
    code = "91500107663584502W"
    rows = [record("北岸", payload={"socialCreditCode": code}), record(code, payload={"uscc": "91300107663584502W"})]
    entity._mark_related([{"records": rows}], code)
    assert [r["related"] for r in rows] == [True, False]
    assert entity_to_dict(name_hash("北岸"), [])["entity"]["uscc"] is None
    assert entity_to_dict(code, [])["entity"]["uscc"] == code
    plan, _ = entity._available_plan(INSTITUTIONS, kind=TargetKind.USCC)
    assert ("medical_device", "cq_credit") in {(c.id, s.id) for _, c, s in plan.items}


async def test_scoped_mcp_preserves_failure_and_passes_options(monkeypatch):
    calls = []

    async def query(inst, channel, value, **kwargs):
        calls.append((channel, kwargs))
        if channel == "algorithm":
            return {"ok": False, "error": {"kind": "timeout", "message": "算法超时"}}
        return {"ok": True, "records": [record("test.invalid", category="icp_beian")]}

    monkeypatch.setattr(entity, "quick_query", query)
    monkeypatch.delenv("QUALIQUERY_API_URL", raising=False)
    data = json.loads(await mcp_server.quali_entity(
        "test.invalid", kind="entity_name", categories=["algorithm"], format="md", mode="force_refresh",
    ))
    assert [key for key, _ in calls] == ["algorithm"]
    assert calls[0][1]["mode"] == "force_refresh"
    assert calls[0][1]["kind"] == "entity_name"
    assert data["channels"][0]["error"]["kind"] == "timeout"
    assert data["summary"]["valid_count"] == 0
    assert "算法超时" in data["markdown"] and "工信部" not in data["markdown"]


async def test_explicit_not_listed_is_not_a_failure(monkeypatch):
    async def query(inst, channel, value, **kwargs):
        if channel == "icp_web":
            return {"ok": True, "records": [{"payload": {"unitName": "青岚"}, "category": "icp_beian"}]}
        if channel == "icp_black":
            return {"ok": True, "records": [record(value, status="not_listed", category="icp_beian")]}
        return {"ok": True, "records": []}

    monkeypatch.setattr(entity, "quick_query", query)
    result = await entity.run_entity("test.invalid", format="md", categories=["icp_beian"])
    assert result["summary"]["not_listed_count"] == 1
    assert "明确未列入" in result["markdown"] and "not_found" not in result["markdown"]
    assert not any(i["channel"] == "违法违规查询" for i in result["skipped"])


async def test_ambiguous_domain_does_not_pick_first_owner(monkeypatch):
    async def ambiguous(*args, **kwargs):
        return {"ok": True, "records": [{"payload": {"unitName": name}} for name in ["青岚", "北岸"]]}

    monkeypatch.setattr(entity, "quick_query", ambiguous)
    result = await entity.resolve("example.invalid")
    assert not result.entity_name and "多个" in result.note


async def test_time_budget_includes_queue(monkeypatch):
    calls = []

    async def slow(*args, **kwargs):
        calls.append(args)
        await asyncio.sleep(1)

    monkeypatch.setattr(entity, "quick_query", slow)
    entity.preview_plan("青岚")  # do not include first-time module discovery in the timer test
    result = await entity.run_entity("青岚", concurrency=1, timeout=1, total_timeout=0.1)
    assert len(calls) == 1
    assert len(result["channels"]) > 1
    assert all(c["error"]["kind"] == "timeout" for c in result["channels"])


async def test_scoped_partial_channel_and_report(monkeypatch):
    async def partial(*args, **kwargs):
        return {"ok": True, "records": [record("青岚"), record("青岚", category="genai")],
                "partial": True, "hint": "仅本页", "pagination": {"returned": 2, "total": 10, "truncated": True}}

    monkeypatch.setattr(entity, "quick_query", partial)
    result = await entity.run_entity("青岚", categories=["algorithm"], format="md")
    assert result["summary"]["by_category"] == {"algorithm": 1}
    assert result["summary"]["channels_partial"] == 1
    assert result["channels"][0]["pagination"]["total"] == 10
    assert "仅本页" in result["markdown"] and "10" in result["markdown"]


async def test_snapshot_replay_does_not_call_sources(monkeypatch, tmp_path):
    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from qualiquery.api.routes_entity import get_evidence, get_snapshot
    from qualiquery.api.routes_meta import delete_history, history
    from qualiquery.core import db
    from qualiquery.core.models import Base
    from qualiquery.net import evidence

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(db, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(evidence.store, "home", tmp_path)
    monkeypatch.setattr(config.history, "save_query_history", True)
    calls = []

    async def query(*args, **kwargs):
        calls.append(args)
        return {"ok": True, "records": [record("青岚", payload={"subjectName": "青岚", "raw": "private"})]}

    monkeypatch.setattr(entity, "quick_query", query)
    try:
        result = await entity.run_entity("青岚", categories=["algorithm"], format="md")
        index = await history(limit=20, offset=0, type="entity")
        assert index["total"] == 1
        item = index["items"][0]
        assert item["id"] == result["history_id"] and item["payload"]["has_snapshot"]
        assert "_snapshot_v1" not in item["payload"]
        saved = await get_snapshot(item["id"])
        assert saved["markdown"] == result["markdown"]
        assert saved["summary"] == result["summary"]
        assert "private" not in json.dumps(saved)
        assert item["payload"]["filtered_categories"] == ["algorithm"]
        fields = await get_evidence(item["id"], "algorithm", 0)
        assert fields["payload"] == {"subjectName": "青岚", "raw": "private"}
        assert fields["observation_id"] == saved["observation_ids"]["algorithm"]
        for channel, index in [("missing", 0), ("algorithm", -1), ("algorithm", 1)]:
            with pytest.raises(HTTPException):
                await get_evidence(item["id"], channel, index)
        file = next(tmp_path.rglob("*.gz"))
        import gzip
        file.write_bytes(gzip.compress(b'[{"raw":"modified"}]'))
        with pytest.raises(HTTPException):
            await get_evidence(item["id"], "algorithm", 0)
        assert (await get_snapshot(item["id"]))["markdown"] == saved["markdown"]
        await delete_history(item["id"])
        with pytest.raises(HTTPException) as exc:
            await get_snapshot(item["id"])
        assert exc.value.status_code == 404
        assert len(calls) == 1
        monkeypatch.setattr(config.history, "max_rows", 1)
        newer = await entity.run_entity("青岚", categories=["algorithm"])
        assert newer["history_id"] != item["id"]
        latest = await entity.run_entity("北岸", categories=["algorithm"])
        index = await history(limit=20, offset=0, type="entity")
        assert index["total"] == 1 and index["items"][0]["id"] == latest["history_id"]
        with pytest.raises(HTTPException):
            await get_snapshot(newer["history_id"])
    finally:
        await engine.dispose()


@pytest.mark.parametrize("keyword", ["青岚", "青" * 256 + "岚"])
async def test_comparison_history_scopes_before_limit(monkeypatch, tmp_path, keyword):
    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from qualiquery.api.routes_entity import get_comparisons, get_snapshot
    from qualiquery.core import db
    from qualiquery.core.entity_history import archive_entity
    from qualiquery.core.models import Base, QueryHistory
    from qualiquery.net import evidence

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(db, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(evidence.store, "home", tmp_path)
    monkeypatch.setattr(config.history, "save_query_history", True)

    async def save(name=keyword, owner="青岚", scope=None):
        report = dict(query=name, resolved={"entity_name": owner}, channels=[], summary={"total_records": 0},
                      skipped=[], generated_at="2026-12-31T00:00:00Z", markdown="private", filtered_categories=scope)
        await archive_entity(report)
        return report["history_id"]

    try:
        first = await save()
        for _ in range(25):
            await save(scope=["algorithm"])
        await save(owner="北岸")
        await save(name=keyword[:-1] + "岸")
        last = await save()
        options = (await get_comparisons(last))["items"]
        assert [item["id"] for item in options] == [first]
        assert set(options[0]) == {"id", "created_at", "result_count"}
        assert options[0]["created_at"].endswith("+00:00")
        async with db.session_scope() as session:
            row = await session.get(QueryHistory, first)
            row.payload = {**row.payload, "_snapshot_v1": "broken!"}
        for fn, key in [(get_comparisons, -1), (get_snapshot, first)]:
            with pytest.raises(HTTPException) as exc:
                await fn(key)
            assert exc.value.status_code == 404
    finally:
        await engine.dispose()


def test_conflicting_validity_is_not_verified():
    summary = entity._summary([{"records": [record("青岚", license_no="DEMO-1", status=status)]}
                               for status in ("valid", "revoked")])
    assert len(summary["conflicts"]) == 1
    assert summary["valid_count"] == summary["revoked_count"] == 0


def test_only_conflicting_status_evidence_within_same_category_counts():
    rows = [record("青岚", license_no="A"), record("青岚", license_no="A", status="unknown"),
            record("青岚", license_no="A", category="patent", status="revoked"),
            record("青岚", license_no="A", status="revoked", related=False)]
    summary = entity._summary([{"records": rows}])
    assert not summary["conflicts"]
    assert summary["valid_count"] == summary["revoked_count"] == 1
    rows.append(record("青岚", license_no="A", status="expired", status_basis="expiry"))
    summary = entity._summary([{"records": rows}])
    assert summary["conflicts"][0]["category"] == "algorithm"
    assert summary["valid_count"] == 0 and summary["revoked_count"] == 1


async def test_partial_domain_observation_reused(monkeypatch):
    calls = []

    async def query(inst, channel, value, **kwargs):
        calls.append(channel)
        if channel == "icp_web":
            return {"ok": True, "partial": True, "records": [
                record("青岚", category="icp_beian", payload={"unitName": "青岚"})]}
        return {"ok": True, "records": []}

    monkeypatch.setattr(entity, "quick_query", query)
    result = await entity.run_entity("example.invalid", mode="force_refresh")
    assert calls.count("icp_web") == 1
    assert not result["resolved"]["entity_name"]
    assert result["summary"]["channels_partial"] == 1
    assert result["summary"]["valid_count"] == 0


def test_inconsistent_holder_fields_require_review_but_joint_patents_can_match():
    records = [record("青岚", payload={"fullName": "青岚", "unitName": "北岸"}),
               record("青岚", payload={"applicants": ["北岸", "青岚"]}, source_id="patent"),
               record("产品 · 青岚", payload={"company_name": "青岚"})]
    entity._mark_related([{"records": records}], "青岚")
    assert [r["related"] for r in records] == [False, True, True]


async def test_web_scope_is_validated_before_dispatch(monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from qualiquery.api.deps import require_auth
    from qualiquery.api.routes_entity import router

    calls = []

    async def query(inst, channel, value, **kwargs):
        calls.append(channel)
        return {"ok": True, "records": []}

    monkeypatch.setattr(entity, "quick_query", query)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_auth] = lambda: None
    params = {"value": "青岚", "categories": ["algorithm", "genai"]}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plan = (await client.get("/entity/plan", params=params)).raise_for_status().json()
        assert plan["planned"] == len(plan["tasks"]) == 2
        assert {task["institution"] for task in plan["tasks"]} == {"网信办"}
        assert plan["categories"]["algorithm"] == "算法备案"
        for invalid in ([], [" "], ["missing", "genai"]):
            assert (await client.post("/entity", json={**params, "categories": invalid})).status_code == 422
        assert (await client.get("/entity", params={"value": "青岚", "categories": "other"})).status_code == 422
        assert not calls
        result = (await client.post("/entity", json={**params, "format": "md"})).raise_for_status().json()
        assert result["filtered_categories"] == ["algorithm", "genai"]
        assert "查询范围：算法备案、生成式 AI 服务备案" in result["markdown"]
        assert sorted(calls) == ["algorithm", "genai"]
        calls.clear()
        await client.get("/entity", params={"value": "青岚", "categories": "algorithm"})
        assert calls == ["algorithm"]
