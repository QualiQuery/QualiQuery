"""重庆信用中国 · 行政许可适配器的契约测试（不联网）。"""

from __future__ import annotations

import pytest

from qualiquery.adapters.base import LookupContext
from qualiquery.adapters.cq_credit import CqCreditAdapter, _classify, _status
from qualiquery.core.normalize import parse_target
from qualiquery.net.transport import SourceUnavailable

USCC = "91500107663584502W"

PAYLOAD = {
    "areaCode": "500119",
    "permit": {
        "baseinfo": {"code": "200000"},
        "respinfo": {
            "PEM": [
                {
                    "ADMI_PERM_DECI_WRIT_NAME": "增值电信业务经营许可证",
                    "ADMI_PERM_DECI_WRIT_NO": "渝A2.B2-20040018",
                    "PERM_INST": "重庆市通信管理局",
                    "COUNTERPART": "重庆市通信产业服务有限公司",
                    "CRNT_STATE": "有效",
                    "PERM_EFF_DATE": "2023-08-25",
                    "PERM_END_DATE": "2028-05-25",
                    "PERM_CONTENT": "信息服务业务（不含互联网信息服务）:重庆市",
                },
                {
                    "ADMI_PERM_DECI_WRIT_NAME": "食品经营许可证",
                    "ADMI_PERM_DECI_WRIT_NO": "JY35001061041976",
                    "PERM_INST": "重庆市沙坪坝区市场监督管理局",
                    "COUNTERPART": "重庆市通信产业服务有限公司",
                    "CRNT_STATE": "注销",
                    "PERM_EFF_DATE": "2021-07-28",
                    "PERM_END_DATE": "2026-07-27",
                    "PERM_CONTENT": "预包装食品销售",
                },
                {
                    "ADMI_PERM_DECI_WRIT_NAME": "医疗器械经营许可证",
                    "ADMI_PERM_DECI_WRIT_NO": "渝食药监械经营许20200001号",
                    "COUNTERPART": "重庆市通信产业服务有限公司",
                    "CRNT_STATE": "有效",
                },
                {
                    "ADMI_PERM_DECI_WRIT_NAME": "排污许可证",
                    "ADMI_PERM_DECI_WRIT_NO": "91500107663584502W001V",
                    "COUNTERPART": "重庆市通信产业服务有限公司",
                    "CRNT_STATE": "有效",
                },
            ]
        },
    },
}


class _Resp:
    def __init__(self, payload):
        self._p = payload

    def json(self):
        return self._p


class _FakeTransport:
    def __init__(self, payload, *, status_ok=True, raw=None):
        self.payload = payload
        self.status_ok = status_ok
        self.raw = raw
        self.calls: list[str] = []

    async def get(self, url, **kwargs):
        self.calls.append(url)
        if self.raw is not None:
            return _Resp(self.raw)
        return _Resp(self.payload)


def _ctx(value, transport, params=None) -> LookupContext:
    return LookupContext(
        target=parse_target(value), transport=transport, params=params or {}  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        ("增值电信业务经营许可证", "", "vatsc"),
        ("食品生产许可证", "", "food_production"),
        ("食品经营许可证", "", "food_business"),
        ("医疗器械经营备案凭证", "", "medical_device_ops"),
        ("网络文化经营许可证", "", "culture_operation"),
        ("排污许可证", "", None),
    ],
)
def test_classify(name, content, expected):
    assert _classify(name, content) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("有效", "valid"), ("注销", "revoked"), ("吊销", "revoked"), ("", "unknown"), ("–", "unknown")],
)
def test_status(raw, expected):
    assert _status(raw) == expected


@pytest.mark.asyncio
async def test_lookup_maps_records_and_skips_unrelated():
    transport = _FakeTransport(PAYLOAD)
    drafts = await CqCreditAdapter().lookup(_ctx(USCC, transport))
    assert len(transport.calls) == 1
    assert USCC in transport.calls[0]
    # 排污许可证不在映射表里，应被跳过
    assert len(drafts) == 3
    categories = {str(d.category) for d in drafts}
    assert categories == {"vatsc", "food_business", "medical_device_ops"}
    telecom = next(d for d in drafts if str(d.category) == "vatsc")
    assert telecom.license_no_raw == "渝A2.B2-20040018"
    assert telecom.expires_at == "2028-05-25"
    assert telecom.authority == "重庆市通信管理局"
    assert str(telecom.status) == "valid"


@pytest.mark.asyncio
async def test_lookup_filters_by_category_param():
    transport = _FakeTransport(PAYLOAD)
    drafts = await CqCreditAdapter().lookup(
        _ctx(USCC, transport, {"categories": ["food_business"]})
    )
    assert len(drafts) == 1
    assert str(drafts[0].category) == "food_business"
    assert str(drafts[0].status) == "revoked"


@pytest.mark.asyncio
async def test_lookup_rejects_non_uscc():
    transport = _FakeTransport(PAYLOAD)
    with pytest.raises(SourceUnavailable):
        await CqCreditAdapter().lookup(_ctx("某公司", transport))
    assert transport.calls == []


@pytest.mark.asyncio
async def test_lookup_rejects_bad_shape():
    transport = _FakeTransport(None, raw={"permit": {"respinfo": {"PEM": "not-a-list"}}})
    from qualiquery.net.transport import ParseError

    with pytest.raises(ParseError):
        await CqCreditAdapter().lookup(_ctx(USCC, transport))
