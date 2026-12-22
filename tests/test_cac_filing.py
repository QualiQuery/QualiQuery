"""网信办备案适配器（实时 LOOKUP 版）的契约测试。

重点锁住三件事：
1. path → category 映射；
2. 状态语义（PASS / PASS_UPDATE 有效，PASS_DEACTIVATE 已注销）；
3. 五类并发查询 + 跨类去重 + 单类失败不影响整次。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import qualiquery.adapters.cac_filing as cac_module
from qualiquery.adapters.base import LookupContext
from qualiquery.adapters.cac_filing import PATHS, CacFilingAdapter, _to_draft
from qualiquery.core.normalize import parse_target
from qualiquery.net.transport import SourceUnavailable

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "cac_alg_ngs.json"


@pytest.fixture(autouse=True)
def _clear_keyword_cache():
    """适配器有 60s 关键词缓存；测试之间必须隔离，否则用例顺序会影响结果。"""
    cac_module._CACHE.clear()
    yield
    cac_module._CACHE.clear()


class _Resp:
    def __init__(self, payload: dict):
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _FakeTransport:
    """按 path 返回预置 JSON；记录请求过的 URL，方便断言。"""

    def __init__(self, by_path: dict[str, dict]):
        self.by_path = by_path
        self.calls: list[str] = []

    async def get(self, url: str, **kwargs):
        self.calls.append(url)
        path = url.split("/api/v3/index/")[1].split("?")[0]
        payload = self.by_path.get(path)
        if payload is None:
            raise RuntimeError("boom")
        return _Resp(payload)


def _ctx(value: str, transport) -> LookupContext:
    return LookupContext(target=parse_target(value), transport=transport)  # type: ignore[arg-type]


def test_path_category_mapping():
    from qualiquery.core.categories import Category

    assert PATHS["alg-ngs"][0] == Category.ALGORITHM
    assert PATHS["alg-gs"][0] == Category.DEEP_SYNTHESIS
    assert PATHS["llm"][0] == Category.GENAI
    assert PATHS["llmr"][0] == Category.GENAI
    assert PATHS["bc"][0] == Category.BLOCKCHAIN
    assert len(PATHS) == 5


@pytest.mark.parametrize(
    ("raw_status", "expected"),
    [
        ("PASS", "valid"),
        ("PASS_UPDATE", "valid"),
        ("PASS_DEACTIVATE", "revoked"),
        ("SOMETHING_NEW", "unknown"),
        (None, "unknown"),
    ],
)
def test_status_mapping(raw_status, expected):
    draft = _to_draft(
        {"recordNo": "网信算备1号", "subjectName": "某公司", "algName": "某算法", "status": raw_status},
        category="algorithm",
        product_field="algName",
        subject_field="subjectName",
        path="alg-ngs",
    )
    assert draft.status == expected


def test_scope_joins_subject_and_product():
    draft = _to_draft(
        {"recordNo": "网信算备440106111018706260015号", "subjectName": "甲", "algName": "乙"},
        category="algorithm",
        product_field="algName",
        subject_field="subjectName",
        path="alg-ngs",
    )
    assert draft.license_no_raw == "网信算备440106111018706260015号"
    assert draft.scope == "甲 · 乙"
    assert draft.confidence == 0.95


@pytest.mark.asyncio
async def test_lookup_queries_all_five_paths_with_keyword():
    fixture = json.loads(FIXTURE.read_text("utf-8")) if FIXTURE.is_file() else {"dataList": []}
    transport = _FakeTransport({path: fixture for path in PATHS})
    drafts = await CacFilingAdapter().lookup(_ctx("腾讯", transport))

    assert len(transport.calls) == 5
    assert all("keyword=" in url for url in transport.calls)
    assert all("pageSize=50" in url for url in transport.calls)
    assert {d.category for d in drafts} <= {p[0] for p in PATHS.values()}


@pytest.mark.asyncio
async def test_lookup_dedupes_same_record_across_paths():
    row = {"recordNo": "网信算备X号", "subjectName": "同一主体", "algName": "同一算法", "status": "PASS"}
    payload = {"code": 0, "dataList": [row], "totalSum": 1}
    transport = _FakeTransport({path: payload for path in PATHS})
    drafts = await CacFilingAdapter().lookup(_ctx("同一主体", transport))
    # 同一个 recordNo 在五类里重复出现，只保留一条
    assert len(drafts) == 1


@pytest.mark.asyncio
async def test_lookup_survives_partial_failure():
    payload = {"code": 0, "dataList": [{"recordNo": "R1", "subjectName": "甲", "algName": "乙"}]}
    transport = _FakeTransport({"alg-ngs": payload})  # 其余四个 path 抛异常
    drafts = await CacFilingAdapter().lookup(_ctx("甲", transport))
    assert len(drafts) == 1


@pytest.mark.asyncio
async def test_lookup_all_failed_raises():
    transport = _FakeTransport({})  # 五个都失败
    with pytest.raises(SourceUnavailable):
        await CacFilingAdapter().lookup(_ctx("甲", transport))


def test_adapter_metadata_matches_realtime():
    from qualiquery.adapters.base import Channel

    adapter = CacFilingAdapter()
    assert adapter.channel is Channel.LOOKUP
    assert adapter.captcha_kind == "none"
