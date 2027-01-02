"""一键全查（`core.entity`）的单元测试——不联网。"""

from __future__ import annotations

import asyncio

import pytest

from qualiquery.core import entity as entity_mod
from qualiquery.core.entity import Resolution, resolve, run_entity, to_markdown
from qualiquery.core.institutions import Channel, Institution, SourceSpec


def _fake_institution() -> Institution:
    return Institution(
        id="t",
        label="测试机构",
        short="测试",
        desc="",
        accent="cyan",
        channels=(
            # 用真实适配器 id，`SourceSpec.available` 才会为真（否则口径会被跳过）
            # 三者的 params 不同，才不会在「按 (source, params) 去重」时被合并成一条
            Channel("ok", "会命中的口径", "", "", (SourceSpec(id="miit_icp", label="源 A", params={"v": "a"}),)),
            Channel("slow", "会超时的口径", "", "", (SourceSpec(id="miit_icp", label="源 B", params={"v": "b"}),)),
            Channel("boom", "会抛错的口径", "", "", (SourceSpec(id="miit_icp", label="源 C", params={"v": "c"}),)),
        ),
    )


@pytest.fixture(autouse=True)
def no_archive(monkeypatch):
    from qualiquery.core.config import config

    monkeypatch.setattr(config.history, "save_query_history", False)


@pytest.fixture()
def fake_quick(monkeypatch):
    async def _fake(institution_id, channel_id, value, *, mode="auto", source=None, **kwargs):
        if channel_id == "ok":
            return {
                "ok": True,
                "elapsed_ms": 12,
                "records": [
                    {"category": "icp_beian", "license_no": "京ICP备1号", "scope": "某公司",
                     "status": "valid", "status_basis": "source",
                     "issued_at": "2024-01-01", "expires_at": None}
                ],
                "error": None,
            }
        if channel_id == "slow":
            await asyncio.sleep(5)
            return {"ok": True, "records": [], "elapsed_ms": 5000, "error": None}
        return {"ok": False, "records": [], "elapsed_ms": 1,
                "error": {"kind": "blocked", "message": "站点风控"}}

    monkeypatch.setattr(entity_mod, "quick_query", _fake)
    return _fake


@pytest.mark.asyncio
async def test_resolve_company_name():
    res = await resolve("北京百度网讯科技有限公司")
    assert res.kind == "entity_name"
    assert res.entity_name == "北京百度网讯科技有限公司"


@pytest.mark.asyncio
async def test_resolve_uscc():
    res = await resolve("91500107663584502W")
    assert res.kind == "uscc"
    assert res.uscc == "91500107663584502W"


@pytest.mark.asyncio
async def test_resolve_domain_uses_icp(monkeypatch):
    async def _fake(institution_id, channel_id, value, **kwargs):
        assert channel_id == "icp_web"
        return {
            "ok": True,
            "records": [{"payload": {"unitName": "北京百度网讯科技有限公司"}, "scope": "baidu.com"}],
            "error": None,
        }

    monkeypatch.setattr(entity_mod, "quick_query", _fake)
    res = await resolve("baidu.com")
    assert res.kind == "domain"
    assert res.entity_name == "北京百度网讯科技有限公司"
    assert res.via == "miit/icp_web"


@pytest.mark.asyncio
async def test_resolve_domain_without_icp(monkeypatch):
    async def _fake(*_, **__):
        return {"ok": True, "records": [], "error": None}

    monkeypatch.setattr(entity_mod, "quick_query", _fake)
    res = await resolve("example.invalid")
    assert res.entity_name is None
    assert res.note and "直接输入公司名称" in res.note


@pytest.mark.asyncio
async def test_run_entity_degrades_and_times_out(fake_quick):
    result = await run_entity("某公司", institutions=[_fake_institution()], timeout=0.3)
    assert result["ok"] is True
    by_channel = {c["channel_id"]: c for c in result["channels"]}
    assert by_channel["ok"]["ok"] is True and by_channel["ok"]["records_count"] == 1
    assert by_channel["slow"]["error"]["kind"] == "timeout"
    assert by_channel["boom"]["error"]["kind"] == "blocked"
    assert result["summary"]["total_records"] == 1
    assert result["summary"]["valid_count"] == 1
    assert result["summary"]["valid_by_basis"]["verified"] == 1
    assert result["summary"]["valid_by_basis"]["unverified"] == 0
    assert result["summary"]["channels_ok"] == 1


@pytest.mark.asyncio
async def test_run_entity_markdown(fake_quick):
    result = await run_entity("某公司", format="md", institutions=[_fake_institution()], timeout=0.3)
    md = result["markdown"]
    assert md.startswith("# 资质全查")
    assert "京ICP备1号" in md
    assert "## 未取到" in md
    assert "站点风控" in md


@pytest.mark.asyncio
async def test_plan_skips_manual_and_inapplicable():
    """MANUAL_ONCE 的源默认不进聚合；只认 USCC 的源在域名/公司名输入下被跳过。"""
    from qualiquery.adapters.registry import get_adapter
    from qualiquery.core.entity import _available_plan
    from qualiquery.core.institutions import INSTITUTIONS
    from qualiquery.core.normalize import TargetKind

    plan, skipped = _available_plan(INSTITUTIONS, kind=TargetKind.ENTITY_NAME)
    ids = {source.id for _i, _c, source in plan.items}
    # 增值电信（需要人工输码）默认跳过；企业信用口径已从目录移除
    assert "vatsc" not in ids
    assert all(source.id != "gsxt_credit" for _i, _c, source in plan.items)
    assert any("人工" in s["reason"] for s in skipped)
    # cq_credit 只认 USCC，公司名输入下应被跳过
    assert "cq_credit" not in ids

    adapter = get_adapter("cq_credit")
    assert adapter is not None


@pytest.mark.asyncio
async def test_plan_dedupes_same_source_and_params():
    from qualiquery.core.entity import _available_plan
    from qualiquery.core.institutions import INSTITUTIONS
    from qualiquery.core.normalize import TargetKind

    plan, _ = _available_plan(INSTITUTIONS, kind=TargetKind.ENTITY_NAME)
    keys = [(s.id, repr(sorted(dict(s.params).items()))) for _i, _c, s in plan.items]
    assert len(keys) == len(set(keys))


def test_cac_markdown_separates_names_escapes_cells_and_keeps_legacy_scope_in_notes():
    rows = [
        {"license_no": "A", "subject_name": "甲|乙\n<公司>", "product_name": "推荐&`检索`\r\n|模型",
         "scope": "不重复展示"},
        {"license_no": "B", "subject_name": "仅主体"},
        {"license_no": "C", "product_name": "仅产品", "related": False},
        {"license_no": "D", "scope": "旧|名称 · <项目>", "payload": {"item": "旧说明"}, "related": False},
    ]
    channel = {"institution": "网信办", "channel": "算法", "source_id": "cac_filing", "ok": True, "records": rows}
    md = to_markdown({"query": "示例", "channels": [channel]})
    table = [line for line in md.splitlines() if line.startswith("|")]
    assert len(table) == 6 and all(line.count("|") == 10 for line in table)
    assert table[0].startswith("| 编号 | 登记主体 | 算法 / 产品 | 状态 |")
    assert table[1].count("---") == 9
    assert table[2].startswith("| A | 甲／乙 &lt;公司&gt; | 推荐&amp;｀检索｀ ／模型 |")
    assert "不重复展示" not in md
    assert table[3].startswith("| B | 仅主体 | — |")
    assert table[4].startswith("| C | — | 仅产品 |") and table[4].endswith("| 主体待核 |")
    assert table[5].startswith("| D | — | — |")
    assert table[5].endswith("| 主体待核 · 旧说明 · 旧／名称 · &lt;项目&gt; |")


@pytest.mark.parametrize("source", ["cac_filing", "miit_icp"])
def test_markdown_keeps_original_scope_column_without_cac_names(source):
    row = {"license_no": "A", "scope": "旧名称 · 服务"}
    if source != "cac_filing":
        row.update(subject_name="其他主体", product_name="其他产品")
    channel = {"institution": "示例", "channel": "备案", "source_id": source, "ok": True, "records": [row]}
    md = to_markdown({"query": "示例", "channels": [channel]})
    assert "| 编号 | 对象 / 主体 | 状态 |" in md
    assert "| A | 旧名称 · 服务 |" in md and "算法 / 产品" not in md


def test_cac_matches_only_the_declared_subject_even_without_payload():
    company = "青岚科技有限公司"
    rows = [
        {"subject_name": company, "product_name": "路线推荐"},
        {"subject_name": "其他公司", "product_name": company},
        {"product_name": company, "scope": company},
        {"subject_name": company, "payload": {"subjectName": "冲突主体"}},
    ]
    for index, row in enumerate(rows):
        row.update(license_no=f"A{index}", category="algorithm", status="valid", status_basis="source")
    channels = [{"source_id": "cac_filing", "ok": True, "records": rows}]
    entity_mod._mark_related(channels, company)
    assert [(r["related"], r["match_kind"]) for r in rows] == [(True, "exact_name")] + [(False, "unconfirmed")] * 3
    summary = entity_mod._summary(channels)
    assert summary["valid_count"] == summary["confirmed_records"] == 1
    assert summary["possibly_unrelated_count"] == 3


def test_to_markdown_handles_empty_channels():
    md = to_markdown(
        {
            "query": "x",
            "resolved": {"kind": "entity_name", "entity_name": "x"},
            "channels": [],
            "summary": {"total_records": 0},
            "generated_at": "2026-01-01T00:00:00Z",
        }
    )
    assert "没有查到任何资质记录" in md


def test_entity_routes_registered_for_both_formats(monkeypatch):
    """回归：`GET /api/entity` 默认 format=json 曾因 response_class 设成
    PlainTextResponse 而 500（dict 无法按 text/plain 序列化），且要跑完十几个源才报错。
    """
    from fastapi.testclient import TestClient

    from qualiquery.main import create_app

    app = create_app()

    # 用假 run_entity 验证两种格式都能返回（不联网）
    from qualiquery.api import routes_entity

    async def fake_run(value, *, format="json", **kwargs):
        payload = {
            "ok": True,
            "query": value,
            "resolved": {"kind": "entity_name", "entity_name": value},
            "channels": [],
            "skipped": [],
            "summary": {"total_records": 0},
            "generated_at": "2026-01-01T00:00:00Z",
        }
        if format == "md":
            payload["markdown"] = "# 资质全查：x"
        return payload

    monkeypatch.setattr(routes_entity, "run_entity", fake_run)
    client = TestClient(app)
    json_resp = client.get("/api/entity", params={"value": "x"})
    assert json_resp.status_code == 200
    assert json_resp.headers["content-type"].startswith("application/json")
    md_resp = client.get("/api/entity", params={"value": "x", "format": "md"})
    assert md_resp.status_code == 200
    assert "text/markdown" in md_resp.headers["content-type"]


@pytest.mark.asyncio
async def test_summary_does_not_count_unverified_valid(monkeypatch):
    """只有「命中」没有有效性依据的记录，不能计进 valid_count（专业尽调的核心诉求）。"""
    from qualiquery.core.entity import _summary

    summary = _summary(
        [
            {
                "ok": True,
                "records": [
                    {"status": "valid", "status_basis": "hit", "category": "icp_beian"},
                    {"status": "valid", "status_basis": "expiry", "category": "icp_beian"},
                    {"status": "valid", "status_basis": "source", "category": "food_production"},
                    {"status": "unknown", "status_basis": "hit", "category": "icp_beian"},
                ],
            }
        ]
    )
    assert summary["valid_count"] == 2
    assert summary["valid_by_basis"] == {"verified": 2, "unverified": 1}
    assert summary["status_basis_counts"]["hit"] == 2


@pytest.mark.asyncio
async def test_run_entity_rejects_empty():
    with pytest.raises(ValueError):
        await run_entity("   ")


@pytest.mark.asyncio
async def test_resolution_as_dict_shape():
    data = Resolution(kind="entity_name", value="x", entity_name="x").as_dict()
    assert set(data) == {"kind", "value", "entity_name", "uscc", "via", "note"}


def test_every_registered_source_has_homepage():
    """报告里的「来源 URL」不能漏源：新加适配器时这条会先红。"""
    from qualiquery.adapters.registry import all_sources
    from qualiquery.core.entity import SOURCE_HOMEPAGES

    registered = {adapter.id for adapter in all_sources()}
    missing = registered - set(SOURCE_HOMEPAGES)
    assert not missing, f"这些适配器没有登记 source_url：{sorted(missing)}"
