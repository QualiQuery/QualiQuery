"""历史库升级、证据和缓存时间的离线回归。"""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from qualiquery.adapters.base import LicenseDraft
from qualiquery.adapters.registry import get_adapter
from qualiquery.api.routes_query import get_job, observation
from qualiquery.core import db, entity_history, jobs
from qualiquery.core.config import config
from qualiquery.core.models import Base, LicenseRecord, Observation, QueryHistory
from qualiquery.core.normalize import parse_target
from qualiquery.core.serializers import record_to_dict
from qualiquery.net import evidence


@pytest.fixture
async def database(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'upgrade.db').as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(config.history, "save_query_history", True)
    monkeypatch.setattr(evidence, "_evidence_dir", lambda: tmp_path)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.parametrize("keep_row", [True, False])
async def test_legacy_sqlite_upgrade_preserves_history_and_never_reuses_ids(database, keep_row):
    async with database.begin() as conn:
        await conn.exec_driver_sql(
            "CREATE TABLE query_history(id INTEGER NOT NULL, type VARCHAR(16) NOT NULL, keyword VARCHAR(256), "
            "result_count INTEGER, payload JSON, created_at DATETIME, PRIMARY KEY(id))"
        )
        await conn.exec_driver_sql("CREATE INDEX custom_history_index ON query_history(keyword)")
        await conn.exec_driver_sql(
            "INSERT INTO query_history VALUES (42, 'entity', '原记录', 0, ?, '2020-01-01')",
            (json.dumps({"tag": "旧版"}),),
        )
        if not keep_row:
            await conn.exec_driver_sql("DELETE FROM query_history")
        await conn.run_sync(Base.metadata.create_all)
        await conn.exec_driver_sql("ALTER TABLE license_records DROP COLUMN status_basis")
        await conn.exec_driver_sql(
            "INSERT INTO license_records (id, entity_key, category, license_no_raw, license_no_normalized, "
            "status, source_id, confidence, cached, observed_at) VALUES "
            "('old', 'key', 'mps_beian', 'A', 'A', 'valid', 'mps_beian', 0.8, 0, '2020-01-01')"
        )
    await db.init_db()
    await db.init_db()
    async with database.connect() as conn:
        assert (await conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE name='custom_history_index'"
        )).scalar_one() == "custom_history_index"
    async with db.session_scope() as session:
        legacy = await session.get(QueryHistory, 42)
        if keep_row:
            assert legacy.keyword == "原记录" and legacy.payload == {"tag": "旧版"}
        else:
            assert legacy is None
        record = await session.get(LicenseRecord, "old")
        assert record.status == "valid" and record.status_basis == "hit"
        assert record_to_dict(record)["status"] == "unknown"
        first = await db.add_history(session, type_="entity", keyword="新记录", count=0, payload={})
        assert first > 42
        await session.execute(delete(QueryHistory))
    await db.init_db()
    async with db.session_scope() as session:
        second = await db.add_history(session, type_="entity", keyword="重启后", count=0, payload={})
        assert second > first


async def test_job_cache_preserves_basis_original_time_and_evidence(database, monkeypatch):
    await db.init_db()
    stamp = "2024-01-02T03:04:05+00:00"
    monkeypatch.setattr(jobs, "iso_now", lambda: stamp)

    class Offline:
        async def aclose(self):
            pass

    async def factory(**kwargs):
        return Offline()

    async def lookup(ctx):
        return [LicenseDraft(category="algorithm", status="valid", status_basis="source", payload={"x": 1})]

    monkeypatch.setattr(jobs, "make_transport", factory)
    monkeypatch.setattr(get_adapter("cac_filing"), "lookup", lookup)
    manager = jobs.JobManager()
    ids = []
    for mode in ("force_refresh", "cache_only"):
        job_id = await manager.submit(parse_target("测试用例"), ["cac_filing"], mode=mode)
        await manager._tasks[job_id]
        job = await get_job(job_id)
        row = job["records"][0]
        assert row["status"] == "valid" and row["status_basis"] == "source"
        assert row["observed_at"] == stamp
        assert row["cached"] == (mode == "cache_only")
        ids.append(row["observation_id"])
    assert ids[0] == ids[1] and ids[0]
    data = await observation(ids[0])
    assert data["observed_at"] == stamp and data["http_status"] == 0
    assert data["summary"]["status_basis"] == ["source"]
    assert data["summary"]["evidence_kind"] == "extracted_payloads"
    assert json.loads(evidence.load_raw(data["response_ref"])) == [{"x": 1}]


async def test_archived_cached_fields_keep_original_time(database):
    await db.init_db()
    result = {
        "query": "示例", "resolved": {}, "skipped": [], "summary": {"total_records": 1},
        "generated_at": "2026-12-31T01:02:03Z", "markdown": "报告",
        "channels": [{
            "channel": "测试", "channel_id": "demo", "source_id": "cac_filing", "cached": True,
            "records": [{"observed_at": "2024-01-02T08:00:00+08:00", "status_basis": "expiry", "payload": {}}],
        }],
    }
    await entity_history.archive_entity(result)
    async with db.session_scope() as session:
        obs = await session.scalar(select(Observation))
        assert obs.observed_at.replace(tzinfo=UTC) == datetime(2024, 1, 2, tzinfo=UTC)
        assert obs.summary["cached"] and obs.summary["status_basis"] == ["expiry"]
