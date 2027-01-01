"""本地名录的版本、迁移、续跑。仅使用临时库和本地模拟响应。"""

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from qualiquery.adapters.base import LicenseDraft
from qualiquery.adapters.customs_credit import credit_draft
from qualiquery.api import routes_entity, routes_quick
from qualiquery.core import db, indexer
from qualiquery.core.config import config
from qualiquery.core.models import IndexCursor, IndexEntry, Observation
from qualiquery.net import evidence
from qualiquery.net.transport import SourceUnavailable


@pytest.fixture
async def database(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'index.db').as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    try:
        await db.init_db()
        yield engine
    finally:
        await engine.dispose()


async def test_legacy_category_and_blank_keys(database):
    async with database.begin() as conn:
        ddl = (await conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name='index_entries'")).scalar_one()
        await conn.exec_driver_sql("DROP TABLE index_entries")
        await conn.exec_driver_sql(ddl.rstrip().removesuffix(")") + ", UNIQUE(source_id, license_no_raw))")
        await conn.exec_driver_sql("CREATE INDEX custom_idx ON index_entries(batch)")
        await conn.exec_driver_sql(
            "INSERT INTO index_entries (id,source_id,category,entity_name,entity_name_norm,entity_key,"
            "license_no_raw,license_no_normalized,status,updated_at) VALUES "
            "('old','customs_credit','customs_credit','示例','示例','示例','X','X','unknown','2000-01-01')"
        )
    await db.init_db()
    await db.init_db()
    async with database.connect() as conn:
        assert (await conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE name='custom_idx'")).scalar_one()
    assert await indexer._flush("customs_credit", [
        LicenseDraft("customs_declaration", "X", "示例"),
    ], set()) == 1
    rows = await indexer.lookup_index("customs_credit", "示例")
    assert len(rows) == 2 and rows[0]["id"] == "old" and rows[0]["stale"] and not rows[1]["stale"]
    drafts = [LicenseDraft("radio_tv_production", "", name) for name in ["甲", "乙", "甲", ""]]
    assert await indexer._flush("nrta_radio_tv", drafts, set()) == 2
    assert (await indexer.lookup_index("nrta_radio_tv", "乙"))[0]["license_no"] == ""
    assert not await indexer.lookup_index("nrta_radio_tv", "号")
    assert not await indexer.lookup_index("nrta_radio_tv", "号", kind="license_no")


async def test_latest_customs_snapshot_wins_without_redating(database):
    source = "customs_credit"

    def draft(name, date):
        return credit_draft({"socialCreditCode": "91111111111111111X", "fullName": name,
                             "creditLvlModfTime": date, "creditLvl": "A"}, tag="credit_high")

    old = draft("旧企业", "2020-01-01")
    new = draft("新企业", "2025-01-01")
    await indexer._flush(source, [old, new], set())
    row, = await indexer.lookup_index(source, "新企业")
    async with db.session_scope() as session:
        stored = await session.get(IndexEntry, row["id"])
        stored.updated_at = datetime(2020, 1, 1, tzinfo=UTC)
    await indexer._flush(source, [old], set())
    row, = await indexer.lookup_index(source, "新企业")
    assert row["stale"] and row["observed_at"] == "2020-01-01T00:00:00+00:00"
    assert row["issued_at"] == "2025-01-01" and row["payload"]["fullName"] == "新企业"
    assert not await indexer.lookup_index(source, "旧企业")


async def test_revoked_evidence_stays_with_its_owner(database):
    await indexer._flush("vatsc_batch", [
        LicenseDraft("vatsc", "X", "甲", "revoked", payload={"uscc": "A", "batch": "notice:12"}),
        LicenseDraft("vatsc", "X", "乙", "unknown", payload={"uscc": "B", "batch": "notice:9"}),
    ], set())
    row, = await indexer.lookup_index("vatsc_batch", "甲")
    assert row["uscc"] == "A" and row["status"] == "revoked" and row["payload"]["batch"] == "notice:12"


class Offline:
    failed = True

    async def get(self, url, **kwargs):
        n = url.split("=")[-1]
        if self.failed and n == "2":
            raise SourceUnavailable("timeout")
        return SimpleNamespace(text=f"<tr><td>示例</td><td>B-0000000{n}</td></tr>")

    async def aclose(self):
        pass


async def test_partial_scan_retries_failed_notice_and_clear_resets_cursor(database, monkeypatch):
    transport = Offline()

    async def factory():
        return transport

    monkeypatch.setattr(indexer, "make_transport", factory)
    source = "vatsc_batch"
    async with db.session_scope() as session:
        session.add(IndexCursor(source_id=source, cursor="1"))
    first = await indexer.refresh_source(source, start=3)
    assert first["partial"] and first["failed_notices"] == [2] and first["cursor"] == "1"
    assert first["inserted"] == 1
    transport.failed = False
    limited = await indexer.refresh_source(source, start=3, max_items=1)
    assert limited["cursor"] == "1" and limited["partial"]
    second = await indexer.refresh_source(source, start=3)
    assert not second["partial"] and second["inserted"] == 1 and second["cursor"] == "3"
    assert await indexer.clear_index(source) == 2
    async with db.session_scope() as session:
        assert await session.get(IndexCursor, source) is None


@pytest.mark.parametrize("source", ["nrta_radio_tv", "customs_credit"])
async def test_partial_resume_does_not_skip_unread_rows(database, monkeypatch, source):
    class Adapter:
        progress = None

        async def refresh(self, cursor, ctx):
            assert cursor == ("feed:2" if source == "customs_credit" else None)
            self.progress = "feed:2" if source == "customs_credit" else "article"
            for name in ("甲", "乙"):
                yield LicenseDraft(source, name, name)
            self.progress = None

    async def factory():
        return Offline()

    async with db.session_scope() as session:
        session.add(IndexCursor(source_id=source, cursor="feed:2" if source == "customs_credit" else "article"))
    monkeypatch.setattr(indexer, "make_transport", factory)
    monkeypatch.setattr(indexer, "get_adapter", lambda key: Adapter())
    first = await indexer.refresh_source(source, max_items=1)
    assert first["partial"] and first["inserted"] == 1
    second = await indexer.refresh_source(source)
    assert not second["partial"] and second["cursor"] is None and second["inserted"] == 1
    assert (await indexer.index_stats())["entries"] == 2


async def test_concurrent_writers_share_one_row_and_preserve_latest_roster(database):
    source = "nrta_radio_tv"

    async def write(year):
        row = LicenseDraft("radio_tv_production", "同一证号", f"示例{year}", payload={"as_of": f"{year}-12-31"})
        return await indexer._flush(source, [row], set())

    assert sum(await asyncio.gather(write(2025), write(2022), write(2026), write(2023))) == 1
    row, = await indexer.lookup_index(source, "示例")
    assert row["snapshot_as_of"] == "2026-12-31"
    assert row["scope"] == "示例2026" and row["issued_at"] is None


async def test_concurrent_cursors_do_not_roll_back(database, monkeypatch):
    ready = asyncio.Event()
    resume = asyncio.Event()

    class Adapter:
        progress = None

        async def refresh(self, cursor, ctx):
            if ctx.params["start"] == 1:
                ready.set()
                await resume.wait()
            self.progress = str(ctx.params["start"])
            yield LicenseDraft("vatsc", "X", "示例", payload={"batch": "notice:" + self.progress})

    async def factory():
        return Offline()

    monkeypatch.setattr(indexer, "make_transport", factory)
    monkeypatch.setattr(indexer, "get_adapter", lambda key: Adapter())
    slow = asyncio.create_task(indexer.refresh_source("vatsc_batch", start=1))
    await asyncio.wait_for(ready.wait(), timeout=3)
    fast = await indexer.refresh_source("vatsc_batch", start=2)
    resume.set()
    assert fast["cursor"] == (await slow)["cursor"] == "2"


@pytest.fixture
async def roster(database, tmp_path, monkeypatch):
    monkeypatch.setattr(config.history, "save_query_history", True)
    monkeypatch.setattr(config.history, "max_rows", 50)
    monkeypatch.setattr(config.auth, "enable", False)
    monkeypatch.setattr(evidence, "_evidence_dir", lambda: tmp_path)
    await indexer._flush("nrta_radio_tv", [
        LicenseDraft("radio_tv_production", "A", "示例机构", payload={"as_of": "2020-12-31"}),
        LicenseDraft("radio_tv_production", "B", "示例机构", payload={"as_of": "2021-12-31"}),
    ], set())
    rows = await indexer.lookup_index("nrta_radio_tv", "示例机构")
    async with db.session_scope() as session:
        stored = await session.get(IndexEntry, rows[0]["id"])
        stored.updated_at = datetime(2022, 6, 12, 12, 30, tzinfo=UTC)


def assert_roster(channel):
    assert channel["stale_count"] == 1 and "超过刷新周期" in channel["hint"]
    assert channel["outcome"] == "hit" and not channel.get("partial")
    old, new = channel["records"]
    assert old["stale"] is True and new["stale"] is False
    assert old["observed_at"] == "2022-06-12T12:30:00+00:00"
    assert old["snapshot_as_of"] == "2020-12-31" and new["snapshot_as_of"] == "2021-12-31"
    assert old["status"] == new["status"] == "unknown"


async def test_snapshot_times_reach_http_and_archived_markdown(roster):
    app = FastAPI()
    app.include_router(routes_quick.router)
    app.include_router(routes_entity.router)
    params = {"value": "示例机构", "categories": "radio_tv_production"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        quick = await client.post("/quick/nrta/radio_tv", json={"value": "示例机构"})
        assert_roster(quick.json())
        page = await client.post("/quick/nrta/radio_tv", json={"value": "示例机构", "pageSize": 1})
        assert page.json()["partial"] and page.json()["stale_count"] == 1
        assert "未取全" in page.json()["hint"] and "刷新周期" in page.json()["hint"]
        report = (await client.get("/entity", params=params)).json()
        assert_roster(report["channels"][0])
        assert report["summary"]["stale_count"] == 1 and report["summary"]["unknown_count"] == 2
        saved = (await client.get(f"/entity/history/{report['history_id']}")).json()
        assert_roster(saved["channels"][0])
        async with db.session_scope() as session:
            obs = await session.get(Observation, report["observation_ids"]["radio_tv"])
            assert obs.summary["record_stale"] == [True, False]
            assert obs.summary["record_snapshot_as_of"] == ["2020-12-31", "2021-12-31"]
        md = await client.get("/entity", params={**params, "format": "md"})
        assert md.headers["content-type"].startswith("text/markdown")
        for text in (md.text, saved["markdown"]):
            assert "名录截止日 2020-12-31" in text and "2022-06" in text
            assert "1 条本地快照超过刷新周期" in text and "已过期" not in text
            assert "快照超过刷新周期" not in next(line for line in text.splitlines() if line.startswith("| B |"))


async def test_snapshot_times_reach_mcp_detail_and_counts_survive_omission(roster, monkeypatch):
    from qualiquery import mcp_server

    monkeypatch.delenv("QUALIQUERY_API_URL", raising=False)
    params = {"value": "示例机构", "categories": ["radio_tv_production"]}
    detail = json.loads(await mcp_server.quali_entity(**params))
    assert_roster(detail["channels"][0])
    assert "payload" not in detail["channels"][0]["records"][0]
    summary = json.loads(await mcp_server.quali_entity(**params, include_records=False))
    assert summary["summary"]["stale_count"] == summary["channels"][0]["stale_count"] == 1
    assert not summary["channels"][0]["records"]
    assert_roster(json.loads(await mcp_server.quali_query("示例机构", institution="nrta", channel="radio_tv")))
    batch = json.loads(await mcp_server.quali_batch(["示例机构"], targets=["nrta/radio_tv"]))
    assert_roster(batch["matrix"][0]["cells"][0])
