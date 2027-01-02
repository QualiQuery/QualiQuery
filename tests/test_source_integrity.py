"""速查、作业与本地索引共用的证据和覆盖边界。全部离线。"""

import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from qualiquery.adapters import miit_icp
from qualiquery.adapters.base import LicenseDraft, LookupContext
from qualiquery.adapters.cac_filing import PATHS, CacFilingAdapter
from qualiquery.adapters.mps_beian import MpsBeianAdapter
from qualiquery.adapters.vatsc import _rows_to_drafts
from qualiquery.core import cache, db, entity, indexer, jobs, service
from qualiquery.core.config import config
from qualiquery.core.institutions import INSTITUTIONS
from qualiquery.core.models import Base, IndexEntry, Job, SourceState
from qualiquery.core.normalize import parse_target
from qualiquery.core.service import cached_record, quick_query


class Offline:
    def __init__(self):
        self.calls = []
        self.responses = {}

    async def get(self, url, **kwargs):
        self.calls.append(url)
        await asyncio.sleep(0.01)
        value = self.responses[urlsplit(url).path.split("/")[-1]]
        if isinstance(value, Exception):
            raise value
        return type("Response", (), {"json": lambda self: value})()

    async def aclose(self):
        pass


@pytest.fixture
async def offline(monkeypatch, tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'offline.db').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(db, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    transport = Offline()

    async def factory(**kwargs):
        return transport

    monkeypatch.setattr(service, "make_transport", factory)
    monkeypatch.setattr(jobs, "make_transport", factory)
    yield transport
    await engine.dispose()


def test_hit_does_not_establish_validity():
    police = MpsBeianAdapter._to_draft({"polnm": "A", "audittime": "2024-01-01"}, fallback="example")
    telecom = _rows_to_drafts({"company_name": "示例", "license_no": "B"})[0]
    for draft in [police, telecom, LicenseDraft(category="example", status="valid")]:
        assert service._resolve_status(draft) == ("unknown", "hit")
    for source in ("mps_beian", "vatsc"):
        row = cached_record({"status": "valid", "status_basis": "source"}, source, None)
        assert (row["status"], row["status_basis"]) == ("unknown", "hit")


@pytest.mark.parametrize("source", ["samr_food", "mct_culture"])
async def test_expiry_is_recomputed_at_read_time(offline, source):
    institution, channel, params = {
        "samr_food": ("samr", "food_production", {"dataset": "production"}),
        "mct_culture": ("mct", "culture_operation", {}),
    }[source]
    key = cache.make_key(source, "示例", {**service.get_adapter(source).default_params(), **params})
    old = {"expires_at": "2000-01-01", "status": "valid", "status_basis": "source", "observed_at": "1999-01-01"}
    await cache.put(key, source, {"records": [old]})
    result = await quick_query(institution, channel, "示例")
    assert result["cached"]
    row = result["records"][0]
    assert (row["status"], row["status_basis"], row["observed_at"]) == ("expired", "expiry", "1999-01-01")
    assert jobs._draft_from_cached(row).status == "expired"


async def test_changed_parser_does_not_reuse_prior_version(offline, monkeypatch):
    source = "cac_filing"
    adapter = service.get_adapter(source)
    offline.responses["alg-ngs"] = {"dataList": [{"recordNo": "A1", "status": "PASS"}], "totalSum": 1}
    first = await quick_query("cac", "algorithm", "示例")
    saved = await quick_query("cac", "algorithm", "示例")
    assert not first["cached"] and saved["cached"] and saved["adapter_version"] == adapter.version
    monkeypatch.setattr(adapter, "version", "next")
    assert service.cached_page(saved, source, {}, cache_only=True) is None
    assert not (await quick_query("cac", "algorithm", "示例"))["cached"]
    assert (await quick_query("cac", "algorithm", "示例"))["adapter_version"] == "next"
    assert len(offline.calls) == 2


async def test_icp_fixture_and_cached_page_are_incomplete(offline, monkeypatch):
    fixture = Path(__file__).parent / "fixtures" / "miit_icp_web.json"
    page = json.loads(fixture.read_text(encoding="utf-8"))
    calls = []

    async def fake_query(*args, **kwargs):
        calls.append(kwargs)
        return page

    monkeypatch.setattr(miit_icp, "query_raw", fake_query)
    for cached in (False, True):
        result = await quick_query("miit", "icp_web", "示例")
        assert result["cached"] is cached
        assert result["outcome"] == "partial" and result["partial"]
        assert result["pagination"] == {
            "returned": 10, "total": 1723, "truncated": True, "inconsistent": True, "page": 1,
        }
        assert "1723" in result["hint"]
    assert len(calls) == 1
    page = {"params": {"list": [], "total": 0}}
    assert (await quick_query("miit", "icp_web", "示例", mode="force_refresh"))["outcome"] == "live_miss"
    assert (await quick_query("miit", "icp_web", "示例"))["outcome"] == "live_miss"
    assert len(calls) == 3
    page = {"params": {"blackListLevel": 2, "domainName": "example.invalid"}}
    assert (await quick_query("miit", "icp_black", "example.invalid"))["outcome"] == "not_listed"


async def test_legacy_icp_reloads_once_except_unpaged_blacklist_and_cache_only(offline, monkeypatch):
    defaults = miit_icp.MiitIcpAdapter.default_params()
    key = cache.make_key("miit_icp", "示例", defaults)
    legacy = {"records": [{"scope": "旧记录", "status": "unknown"}]}
    await cache.put(key, "miit_icp", legacy)
    _, meta = service.cached_page(legacy, "miit_icp", defaults, cache_only=True)
    assert meta["partial"]
    calls = []

    async def query(*args, **kwargs):
        calls.append(args)
        return {"params": {"list": [{"domain": "example.invalid"}], "total": 1}}

    monkeypatch.setattr(miit_icp, "query_raw", query)
    for cached in (False, True):
        result = await quick_query("miit", "icp_web", "示例")
        assert result["cached"] is cached and result["outcome"] == "hit"
        assert result["records"][0]["scope"] == "example.invalid"
    black_key = cache.make_key("miit_icp", "example.invalid", {**defaults, "icp_type": "bweb"})
    await cache.put(black_key, "miit_icp", {"records": [{"status": "not_listed"}]})
    result = await quick_query("miit", "icp_black", "example.invalid")
    assert result["cached"] and result["outcome"] == "not_listed"
    assert len(calls) == 1


async def test_job_writes_page_for_quick_and_reads_it_back(offline, monkeypatch):
    offline.responses["alg-ngs"] = {"dataList": [{"recordNo": "A1", "status": "PASS"}], "totalSum": 100}
    manager = jobs.JobManager()

    async def fake_save(*args):
        return "local"

    monkeypatch.setattr(manager, "_save_observation", fake_save)
    for mode in ("force_refresh", "cache_only"):
        job_id = await manager.submit(parse_target("示例"), ["cac_filing"], mode=mode, params={"categories": ["algorithm"]})
        await manager._tasks[job_id]
        async with db.session_scope() as session:
            job = await session.get(Job, job_id)
            assert job.state == "partial"
            assert job.per_source["cac_filing"]["pagination"]["total"] == 100
        result = await quick_query("cac", "algorithm", "示例")
        assert result["cached"] and result["partial"] and result["pagination"]["total"] == 100
        assert result["records"][0]["status_basis"] == "source"
    assert len(offline.calls) == 1


async def test_cac_names_survive_api_cache_and_mcp_projections(offline, monkeypatch):
    from qualiquery import mcp_server as mcp
    from qualiquery.api import routes_entity, routes_quick

    monkeypatch.delenv("QUALIQUERY_API_URL", raising=False)
    monkeypatch.setattr(config.history, "save_query_history", False)
    owner = "甲 · 乙科技有限公司"
    fields = {"alg-ngs": "algName", "alg-gs": "algName", "bc": "serviceName", "llm": "modelName", "llmr": "modelName"}
    for path, field in fields.items():
        row = {"recordNo": path, "subjectName": owner, field: f"{path} · 产品", "status": "PASS"}
        offline.responses[path] = {"dataList": [row], "totalSum": 1}

    def check(record, *, full):
        path = record["license_no"]
        assert record["subject_name"] == owner
        assert record["product_name"] == f"{path} · 产品"
        assert record["scope"] == f"{owner} · {path} · 产品"
        assert ("payload" in record) is full
        if full:
            assert record["payload"][fields[path]] == record["product_name"]

    categories = ["algorithm", "deep_synthesis", "blockchain", "genai"]
    api = await routes_entity.post_entity(routes_entity.EntityRequest(value=owner, categories=categories))
    rows = [row for channel in api["channels"] for row in channel["records"]]
    assert {row["license_no"] for row in rows} == set(fields)
    for row in rows:
        check(row, full=True)
    quick = await routes_quick.quick("cac", "algorithm", routes_quick.QuickRequest(value=owner))
    assert quick["cached"]
    check(quick["records"][0], full=True)

    for full in (False, True):
        single = json.loads(await mcp.quali_query(owner, "cac", "algorithm", include_payload=full))
        check(single["records"][0], full=full)
        batch = json.loads(await mcp.quali_batch([owner], ["cac/genai"], include_payload=full))
        records = batch["matrix"][0]["cells"][0]["records"]
        assert len(records) == 2
        for row in records:
            check(row, full=full)

    detail = json.loads(await mcp.quali_entity(owner, categories=categories))
    rows = [row for channel in detail["channels"] for row in channel["records"]]
    assert len(rows) == 5 and len(offline.calls) == 5
    for row in rows:
        check(row, full=False)
        assert row["related"] and row["match_kind"] == "exact_name"


def test_legacy_cac_names_are_recovered_only_from_explicit_fields():
    old = {"category": "algorithm", "scope": "甲 · 乙", "payload": {"subjectName": " 甲 ", "algName": "乙"}}
    result = cached_record(old, "cac_filing", None)
    assert (result["subject_name"], result["product_name"], result["scope"]) == ("甲", "乙", "甲 · 乙")
    assert "subject_name" not in old and "product_name" not in old
    partial = cached_record({**old, "subject_name": "现名"}, "cac_filing", None)
    assert (partial["subject_name"], partial["product_name"]) == ("现名", "乙")
    for payload in (None, {}, "甲 · 乙", {"subjectName": ["甲"], "algName": " "}, {"_path": "llm", "algName": "乙"}):
        result = cached_record({**old, "payload": payload}, "cac_filing", None)
        assert "subject_name" not in result and "product_name" not in result
    result = cached_record({**old, "payload": {"subjectName": "甲", "modelName": "乙"}}, "cac_filing", None)
    assert result["subject_name"] == "甲" and "product_name" not in result
    product = cached_record({**old, "payload": {"algName": "甲"}}, "cac_filing", None)
    assert product["product_name"] == "甲" and "subject_name" not in product
    entity._mark_related([{"source_id": "cac_filing", "records": [product]}], "甲")
    assert not product["related"]
    unrelated = cached_record(old, "miit_icp", None)
    assert "subject_name" not in unrelated and "product_name" not in unrelated


async def test_cac_coalesces_only_identical_active_pages(offline):
    adapter = CacFilingAdapter()
    offline.responses = {p: {"dataList": [], "totalSum": 0} for p in PATHS}
    contexts = [
        LookupContext(parse_target("A&B"), offline, {"categories": [category]})
        for category in ("algorithm", "deep_synthesis", "genai", "blockchain", "genai")
    ]
    await asyncio.gather(*(adapter.lookup(ctx) for ctx in contexts))
    assert len(offline.calls) == 5
    assert all(parse_qs(urlsplit(url).query)["keyword"] == ["A&B"] for url in offline.calls)
    await adapter.lookup(contexts[0])
    assert len(offline.calls) == 6


async def test_cac_concurrent_quick_queries_share_cache_and_health(offline, monkeypatch):
    offline.responses = {p: {"dataList": [{"recordNo": p}], "totalSum": 1} for p in PATHS}
    ready = asyncio.Barrier(3)

    async def simultaneous():
        await asyncio.wait_for(ready.wait(), timeout=5)
        return offline

    monkeypatch.setattr(service, "make_transport", simultaneous)
    results = await asyncio.gather(*(quick_query("cac", "algorithm", "示例") for _ in range(3)))
    assert len(offline.calls) == 1
    assert all(r["outcome"] == "hit" for r in results)
    async with db.session_scope() as session:
        state = await session.get(SourceState, "cac_filing")
        assert state.total == state.ok == 3


async def test_cac_failures_are_scoped_and_not_cached(offline):
    offline.responses = {
        "alg-ngs": RuntimeError("offline"),
        "llm": {"dataList": [{"recordNo": "A", "status": "PASS"}], "totalSum": 1},
        "llmr": RuntimeError("offline"),
    }
    failed = await quick_query("cac", "algorithm", "示例")
    assert not failed["ok"] and failed["outcome"] == "failed"
    assert failed["failed_paths"] == ["alg-ngs"] and len(offline.calls) == 1
    result = await quick_query("cac", "genai", "示例")
    assert result["ok"] and result["partial"] and result["outcome"] == "partial"
    assert result["failed_paths"] == ["llmr"] and "llmr" in result["hint"]
    assert result["records"][0]["status_basis"] == "source"
    offline.responses["llmr"] = {"dataList": [], "totalSum": 0}
    result = await quick_query("cac", "genai", "示例")
    assert not result["cached"] and result["outcome"] == "hit"
    assert result["pagination"]["total"] == 1


async def test_cac_pagination_and_force_refresh(offline):
    offline.responses["alg-ngs"] = {"dataList": [{"recordNo": "1"}], "totalSum": 18, "totalPage": 18}
    for mode in ("auto", "auto", "force_refresh"):
        result = await quick_query("cac", "algorithm", "示例", page_num=2, page_size=1, mode=mode)
        assert result["pagination"]["total"] == 18
        assert result["partial"] and result["pagination"]["truncated"]
    assert len(offline.calls) == 2
    assert all("page=2&pageSize=1" in url for url in offline.calls)


async def test_index_empty_miss_and_pagination(offline):
    empty = await quick_query("miit", "vatsc_batch", "示例")
    assert not empty["ok"] and empty["outcome"] == empty["error"]["kind"] == "index_empty"
    drafts = [LicenseDraft("vatsc", f"证{i:02}", scope="示例", status="valid") for i in range(22)]
    await indexer._flush("vatsc_batch", drafts, set())
    miss = await quick_query("miit", "vatsc_batch", "其他")
    assert miss["ok"] and miss["outcome"] == "snapshot_miss"
    first = await quick_query("miit", "vatsc_batch", "示例")
    assert first["partial"] and first["pagination"]["total"] == 22
    assert first["pagination"]["returned"] == 20 and "22" in first["hint"]
    assert first["records"][0]["status"] == "unknown"
    second = await quick_query("miit", "vatsc_batch", "示例", page_num=2)
    assert [r["license_no"] for r in second["records"]] == ["证20", "证21"]


@pytest.mark.parametrize(("source", "key"), [("customs_credit", "socialCreditCode"), ("nrta_radio_tv", "uscc")])
async def test_uscc_matches_new_and_legacy_index_rows(offline, source, key):
    code = "91111111111111111X"
    draft = LicenseDraft("example", "示例证号", scope="示例", payload={key: code})
    await indexer._flush(source, [draft], set())
    rows = await indexer.lookup_index(source, code.lower())
    assert len(rows) == 1 and rows[0]["uscc"] == code
    async with db.session_scope() as session:
        stored = await session.get(IndexEntry, rows[0]["id"])
        assert stored.uscc == code
        stored.uscc = None
    assert len(await indexer.lookup_index(source, code)) == 1


async def test_customs_category_precedes_matching_count_and_pagination(offline, monkeypatch):
    monkeypatch.setattr(config.history, "save_query_history", False)
    customs = [i for i in INSTITUTIONS if i.id == "customs"]
    credits = [LicenseDraft("customs_credit", f"A{i:02}", scope="青岚") for i in range(22)]
    await indexer._flush("customs_credit", credits, set())
    # 仅有信用索引，不能把空的报关备案索引显示为已查过。
    result = await quick_query("customs", "customs_declaration", "青岚")
    assert result["outcome"] == "index_empty"
    await indexer._flush("customs_credit", [
        LicenseDraft("customs_declaration", "Z01", scope="青岚"),
        LicenseDraft("customs_declaration", "Z02", scope="青岚"),
    ], set())
    second = await quick_query("customs", "customs_declaration", "青岚", page_num=2, page_size=1)
    assert [r["license_no"] for r in second["records"]] == ["Z02"]
    assert second["pagination"] == {"returned": 1, "page": 2, "total": 2, "truncated": True}
    missed = await quick_query("customs", "customs_declaration", "北岸")
    assert missed["outcome"] == "snapshot_miss" and "2 条" in missed["hint"] and "24 条" not in missed["hint"]
    for categories, total in ((["customs_credit"], 22), (["customs_declaration"], 2),
                              (["customs_credit", "customs_declaration"], 24), (None, 24)):
        result = await entity.run_entity("青岚", institutions=customs, categories=categories)
        assert len(result["channels"]) == 1
        channel = result["channels"][0]
        if total == 24:
            assert "报关单位备案" in channel["channel"] and "企业信用等级" in channel["channel"]
        assert channel["pagination"]["total"] == total
        assert channel["pagination"]["returned"] == channel["records_count"] == min(total, 20)
        assert channel["outcome"] == ("partial" if total > 20 else "hit")
        if categories:
            assert all(r["category"] in categories for r in channel["records"])


async def test_index_forced_kind_does_not_reinterpret_credit_code(offline):
    code = "91111111111111111X"
    await indexer._flush("customs_credit", [
        LicenseDraft("customs_credit", "A", scope="青岚", payload={"socialCreditCode": code}),
        LicenseDraft("customs_credit", "B", scope=code),
        LicenseDraft("customs_credit", "C", scope="A"),
    ], set())
    for value, kind, license_no in ((code, "uscc", "A"), (code, "entity_name", "B"),
                                    ("A", "license_no", "A"), ("A", "entity_name", "C")):
        result = await quick_query("customs", "customs_credit", value, kind=kind)
        assert [r["license_no"] for r in result["records"]] == [license_no]


async def test_forced_kind_cache_isolated_but_shared_between_jobs_and_quick(offline, monkeypatch):
    calls = []
    manager = jobs.JobManager()

    async def lookup(ctx):
        calls.append(str(ctx.target.kind))
        return [LicenseDraft("mps_beian", str(ctx.target.kind))]

    monkeypatch.setattr(service.get_adapter("mps_beian"), "lookup", lookup)
    for kind, cached in ((None, False), ("domain", True), ("entity_name", False), ("entity_name", True)):
        result = await quick_query("mps", "mps_beian", "example.invalid", kind=kind)
        assert result["cached"] is cached
        assert result["records"][0]["license_no"] == (kind or "domain")
    target = parse_target("example.invalid", "entity_name")
    job_id = await manager.submit(target, ["mps_beian"], mode="cache_only")
    await manager._tasks[job_id]
    async with db.session_scope() as session:
        job = await session.get(Job, job_id)
        assert job.state == "done" and job.per_source["mps_beian"]["cached"]
    assert calls == ["domain", "entity_name"]
