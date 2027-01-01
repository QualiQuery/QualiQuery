"""ICP 适配器解析契约测试（离线，用真实响应样本回放）。

样本来源：P0 端到端验证时保存的真实响应（``data/tmp_icp_e2e.json``）。
注意样本含真实企业信息，属于公开公示数据，仅用于解析测试。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from qualiquery.adapters.miit_icp import MiitIcpAdapter, icp_types

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "miit_icp_web.json"
BLACK_FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "miit_icp_black_not_listed.json"


def test_types_cover_both_channels():
    items = {item["type"]: item for item in icp_types()}
    assert set(items) == {"web", "app", "mapp", "kapp", "bweb", "bapp", "bmapp", "bkapp"}
    assert items["web"]["black"] is False
    assert items["bweb"]["black"] is True
    assert items["app"]["serviceType"] == 6


def test_to_draft_maps_fields():
    row = {
        "domain": "tencent.com",
        "unitName": "深圳市腾讯计算机系统有限公司",
        "natureName": "企业",
        "mainLicence": "粤B2-20090059",
        "serviceLicence": "粤B2-20090059-1",
        "updateRecordTime": "2023-05-06",
    }
    draft = MiitIcpAdapter._to_draft(row, is_black=False)
    assert draft.category == "icp_beian"
    assert draft.license_no_raw == "粤B2-20090059"
    assert draft.license_no_normalized == "粤B2-20090059"
    assert draft.scope == "tencent.com"
    assert draft.issued_at == "2023-05-06"
    assert draft.status == "unknown"  # 备案没有有效期，命中不等于有效
    assert draft.confidence == 0.95


def test_to_draft_without_license_lowers_confidence():
    draft = MiitIcpAdapter._to_draft({"domain": "example.com"}, is_black=False)
    assert draft.license_no_raw == ""
    assert draft.confidence == 0.8


def test_to_draft_black_record_does_not_imply_revocation():
    draft = MiitIcpAdapter._to_draft({"domainName": "bad.example", "mainLicence": "x"}, is_black=True, black_semantics="listed")
    assert draft.status == "unknown"
    assert draft.status_basis == "hit"
    assert draft.payload["qualiquery_result"]["semantic"] == "listed"


def test_to_draft_black_not_listed_is_explicit_and_low_confidence():
    draft = MiitIcpAdapter._to_draft(
        {"domainName": "example.com", "blackListLevel": 2},
        is_black=True,
        black_semantics="not_listed",
    )
    assert draft.status == "not_listed"
    assert draft.scope == "example.com"
    assert draft.confidence < 0.8
    assert draft.payload["qualiquery_result"]["semantic"] == "not_listed"


def test_to_draft_black_unknown_is_not_a_clean_result():
    draft = MiitIcpAdapter._to_draft(
        {"domainName": "example.com", "_qualiquery_semantics": "unknown"},
        is_black=True,
    )
    assert draft.status == "unknown"
    assert draft.confidence < 0.6


@pytest.mark.skipif(not FIXTURE.is_file(), reason="缺少真实响应样本")
def test_fixture_replays_to_records():
    """真实响应回放：确保解析不依赖网络，且能产出至少一条记录。"""
    payload = json.loads(FIXTURE.read_text("utf-8"))
    rows = (payload.get("params") or {}).get("list") or []
    assert rows, "样本应至少含一条记录"
    drafts = [MiitIcpAdapter._to_draft(row, is_black=False) for row in rows]
    assert all(d.category == "icp_beian" for d in drafts)
    assert any(d.license_no_raw for d in drafts)



def test_black_fixture_preserves_not_listed_semantics():
    payload = json.loads(BLACK_FIXTURE.read_text("utf-8"))
    row = payload["params"]
    draft = MiitIcpAdapter._to_draft(row, is_black=True, black_semantics="not_listed")
    assert draft.status == "not_listed"
    assert draft.payload["blackListLevel"] == 2
    assert "永久安全" in draft.payload["qualiquery_result"]["explanation"]
