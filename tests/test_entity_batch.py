"""批量一键全查的测试（不联网）。"""

from __future__ import annotations

import asyncio

import pytest

from qualiquery.core import entity_batch


@pytest.fixture(autouse=True)
def _clean():
    entity_batch._BATCHES.clear()
    yield
    entity_batch._BATCHES.clear()


@pytest.mark.asyncio
async def test_batch_runs_and_records_history_ids(monkeypatch):
    async def fake_run(value, *, timeout=25.0, **kwargs):
        await asyncio.sleep(0.01)
        return {
            "resolved": {"entity_name": value},
            "summary": {"total_records": 2, "channels_ok": 3},
            "history_id": 7,
        }

    monkeypatch.setattr(entity_batch, "run_entity", fake_run)
    batch = entity_batch.submit(["a", "b"])
    assert batch.total == 2
    for _ in range(100):
        if batch.state == "done":
            break
        await asyncio.sleep(0.02)
    assert batch.state == "done"
    assert batch.done == 2
    assert all(item["ok"] for item in batch.items)
    assert batch.items[0]["history_id"] == 7


@pytest.mark.asyncio
async def test_batch_isolates_failures(monkeypatch):
    async def flaky(value, *, timeout=25.0, **kwargs):
        if value == "bad":
            raise RuntimeError("boom")
        return {"resolved": {}, "summary": {"total_records": 1, "channels_ok": 1}, "history_id": 1}

    monkeypatch.setattr(entity_batch, "run_entity", flaky)
    batch = entity_batch.submit(["good", "bad"])
    for _ in range(100):
        if batch.state == "done":
            break
        await asyncio.sleep(0.02)
    assert batch.done == 2
    assert batch.items[0]["ok"] is True
    assert batch.items[1]["ok"] is False
    assert batch.items[1]["error"]["kind"] == "internal"


def test_batch_rejects_empty_and_oversize():
    with pytest.raises(ValueError):
        entity_batch.submit([])
    with pytest.raises(ValueError):
        entity_batch.submit([f"x{i}" for i in range(entity_batch.MAX_ITEMS + 1)])


@pytest.mark.asyncio
async def test_batch_dedupes():
    batch = entity_batch.submit(["a", "a", " b "])
    assert batch.total == 2
