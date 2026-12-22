"""医疗器械经营许可/备案（``nmpa_device``）契约测试（离线）。

样本来源：2026-12-20 在 ``datasearch.nmpa.gov.cn`` 页面内实测
``pajax.hasTokenGet(api.queryList, {itemId:"ff8080818046502f0180df06de3234d8", …})``
的真实响应，见 ``tests/fixtures/nmpa_device_search.json``（与真实响应同构，字段名/层级未改）。

页内查询（``_page.query_list``）用假实现替换，测试不联网、不起浏览器。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from qualiquery.adapters.base import Channel, LicenseStatus, LookupContext
from qualiquery.adapters.nmpa_device import DATASETS, NmpaDeviceAdapter, parse_rows
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind, parse_target
from qualiquery.net.transport import SourceBlocked, SourceUnavailable

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "nmpa_device_search.json"


def fixture_envelope() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text("utf-8"))


# ---------------------------------------------------------------- 元数据
def test_metadata_matches_contract():
    adapter = NmpaDeviceAdapter()
    assert adapter.id == "nmpa_device"
    assert adapter.channel is Channel.LOOKUP
    assert adapter.categories == (Category.MEDICAL_DEVICE_OPS,)

    d = NmpaDeviceAdapter.descriptor().as_dict()
    assert d["channel"] == "lookup"
    assert d["categories"] == ["medical_device_ops"]
    # 瑞数 + 应用层签名 → 必须真浏览器，但不是人工题
    assert d["requires"] == ["browser"]
    assert d["captcha"] == "none"


def test_dataset_ids_come_from_site_catalog():
    assert DATASETS["lic"][0] == "ff8080818046502f0180df06de3234d8"
    assert DATASETS["ba"][0] == "ff8080818046502f0180df094b2a3506"
    assert "许可" in DATASETS["lic"][1]
    assert "备案" in DATASETS["ba"][1]


def test_default_params_declared_for_cache_key_alignment():
    assert NmpaDeviceAdapter.default_params() == {"dataset": "both", "page_size": 10}


# ---------------------------------------------------------------- 信封解析
def test_parse_rows_reads_real_envelope():
    rows = parse_rows(fixture_envelope())
    assert len(rows) == 3
    assert rows[0]["f0"] == "粤深药监械经营许20269854号"


@pytest.mark.parametrize(
    ("envelope", "message"),
    [
        ({"code": 500, "data": None, "message": "sign or timestamp is empty"}, "sign"),
        ({"code": None, "data": None, "message": "查询返回空信封"}, "空信封"),
    ],
)
def test_parse_rows_rejects_non_200(envelope: dict[str, Any], message: str):
    with pytest.raises(SourceBlocked) as excinfo:
        parse_rows(envelope)
    assert message in str(excinfo.value)


def test_parse_rows_rejects_structural_change():
    with pytest.raises(SourceBlocked):
        parse_rows({"code": 200, "data": {"list": {"oops": 1}}})
    with pytest.raises(SourceBlocked):
        parse_rows("not-a-dict")


def test_parse_rows_none_list_is_empty_not_error():
    # 站点的"查无数据"是 data.list 缺失/为 null，属于负证据，不是失败
    assert parse_rows({"code": 200, "data": {"total": 0}}) == []
    assert parse_rows({"code": 200, "data": None}) == []


# ---------------------------------------------------------------- 字段映射
def test_to_draft_maps_license_no_and_company():
    row = fixture_envelope()["data"]["list"][0]
    draft = NmpaDeviceAdapter._to_draft(row, dataset="lic")
    assert draft.category == Category.MEDICAL_DEVICE_OPS
    assert draft.license_no_raw == row["f0"]
    assert draft.scope == row["f1"]
    assert draft.status == LicenseStatus.UNKNOWN  # 列表层无有效期，不臆断有效
    # 列表接口没有有效期/发证机关，必须留空而不是编一个
    assert draft.issued_at is None and draft.expires_at is None and draft.authority is None
    assert draft.payload["dataset"] == "lic"
    assert draft.payload["item_name"] == DATASETS["lic"][1]


def test_to_draft_keeps_provincial_license_grammar():
    draft = NmpaDeviceAdapter._to_draft(
        {"f0": "粤深食药监械经营备20150986号", "f1": "某公司"}, dataset="ba"
    )
    assert draft.license_no_raw == "粤深食药监械经营备20150986号"
    # 归一化只做辅助键，不改写文法
    assert draft.license_no_normalized == "粤深食药监械经营备20150986"


def test_to_draft_without_license_no_is_low_confidence():
    draft = NmpaDeviceAdapter._to_draft({"f1": "某公司"}, dataset="ba")
    assert draft.confidence < 0.9
    assert draft.scope == "某公司"


# ---------------------------------------------------------------- lookup 编排
def ctx_for(target: str, **params: Any) -> LookupContext:
    return LookupContext(
        target=parse_target(target),
        transport=object(),  # 浏览器路径不用 transport
        params=params,
    )


@pytest.fixture()
def fake_page(monkeypatch):
    """把页内查询换成按 itemId 回放固定信封的假实现，并记录调用。"""
    calls: list[dict[str, Any]] = []

    async def fake_query_list(item_id: str, keyword: str, **kwargs: Any) -> dict[str, Any]:
        calls.append({"item_id": item_id, "keyword": keyword, **kwargs})
        envelope = fixture_envelope()
        # 让两个数据集返回不同编号，便于断言"两个都查了"
        if item_id == DATASETS["ba"][0]:
            envelope["data"]["list"] = [
                {"f0": "粤深食药监械经营备20150986号", "f1": "某药店", "f2": "x"}
            ]
        return envelope

    import qualiquery.adapters.nmpa_device as pkg

    monkeypatch.setattr(pkg._page, "query_list", fake_query_list)
    return calls


async def test_lookup_queries_both_datasets_by_default(fake_page):
    drafts = await NmpaDeviceAdapter().lookup(ctx_for("某药房连锁有限公司"))

    assert [c["item_id"] for c in fake_page] == [DATASETS["lic"][0], DATASETS["ba"][0]]
    assert fake_page[0]["keyword"] == "某药房连锁有限公司"
    assert {d.category for d in drafts} == {Category.MEDICAL_DEVICE_OPS}
    assert len(drafts) == 4  # 许可 3 条 + 备案 1 条（fake 回放）
    assert {d.payload["dataset"] for d in drafts} == {"lic", "ba"}


async def test_lookup_dataset_filter(fake_page):
    drafts = await NmpaDeviceAdapter().lookup(ctx_for("某公司", dataset="ba"))
    assert [c["item_id"] for c in fake_page] == [DATASETS["ba"][0]]
    assert len(drafts) == 1


async def test_lookup_rejects_unknown_dataset(fake_page):
    with pytest.raises(SourceUnavailable):
        await NmpaDeviceAdapter().lookup(ctx_for("某公司", dataset="nope"))
    assert fake_page == []


async def test_lookup_uses_normalized_query_value(monkeypatch, fake_page):
    # 归一化值（全角括号转半角）才是发给站点的检索词
    await NmpaDeviceAdapter().lookup(ctx_for("某某（深圳）有限公司"))
    assert fake_page[0]["keyword"] == "某某(深圳)有限公司"


async def test_lookup_propagates_blocked_envelope(monkeypatch, fake_page):
    async def blocked(item_id: str, keyword: str, **kwargs: Any) -> dict[str, Any]:
        return {"code": None, "data": None, "message": "查询返回空信封"}

    import qualiquery.adapters.nmpa_device as pkg

    monkeypatch.setattr(pkg._page, "query_list", blocked)
    with pytest.raises(SourceBlocked):
        await NmpaDeviceAdapter().lookup(ctx_for("某公司", dataset="lic"))


async def test_lookup_maps_page_unavailable_to_source_unavailable(monkeypatch):
    import qualiquery.adapters.nmpa_device as pkg

    async def broken(item_id: str, keyword: str, **kwargs: Any) -> dict[str, Any]:
        raise pkg._page.PageUnavailable("没有可用的浏览器内核")

    monkeypatch.setattr(pkg._page, "query_list", broken)
    with pytest.raises(SourceUnavailable) as excinfo:
        await NmpaDeviceAdapter().lookup(ctx_for("某公司", dataset="lic"))
    assert "浏览器" in str(excinfo.value)


async def test_lookup_by_license_no_target_kind():
    # 目标类型是证号时，检索词仍是归一化值（去尾部"号"、去空白）
    ctx = ctx_for("粤深药监械经营许20269854号")
    assert ctx.target.kind is TargetKind.LICENSE_NO
    assert ctx.query_value == "粤深药监械经营许20269854"
