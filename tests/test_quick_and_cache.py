"""速查通道与缓存的契约测试。

重点保障两件容易回归的事：
1. 两条通道（作业 / 速查）必须算出**同一个缓存键**，否则互相 miss；
2. 时间出口必须带时区偏移，否则前端又会出现「480 分 1 秒」。
"""

from __future__ import annotations

from datetime import UTC, datetime

from qualiquery.adapters.base import LookupContext
from qualiquery.adapters.miit_icp import MiitIcpAdapter
from qualiquery.core.cache import make_key
from qualiquery.core.institutions import find_channel, find_source, list_institutions
from qualiquery.core.normalize import parse_target
from qualiquery.core.timeutil import elapsed_ms, iso


def test_institutions_shape():
    items = list_institutions()
    ids = {item["id"] for item in items}
    assert {"miit", "cac", "mps", "samr", "nmpa", "customs", "mct", "nrta"} <= ids
    miit = next(i for i in items if i["id"] == "miit")
    assert miit["available"] is True
    assert len(miit["channels"]) >= 5
    # 不变量：available 必须与 channels 的可用性一致（不能有「机构不可用但口径可用」的悖论）
    for item in items:
        ch_any = any(ch["available"] for ch in item["channels"])
        assert item["available"] is ch_any
    # 至少有一家可用（只要注册了适配器）
    assert any(i["available"] for i in items)


def test_find_channel():
    found = find_channel("miit", "icp_web")
    assert found is not None
    institution, channel = found
    assert institution.id == "miit"
    primary = channel.primary()
    assert primary is not None and primary.params["icp_type"] == "web"
    assert find_channel("miit", "nope") is None
    assert find_channel("nope", "icp_web") is None


def test_find_source_prefers_explicit_then_primary():
    """三层模型：同一口径可以有多个渠道，显式指定优先，否则用首选。"""
    resolved = find_source("miit", "vatsc")
    assert resolved is not None
    _inst, _channel, source = resolved
    assert source.id == "vatsc"

    # 重庆信用中国不再作为增值电信实时口径的可选源。
    explicit = find_source("miit", "vatsc", "cq_credit")
    assert explicit is not None and explicit[2].id == "vatsc"

    # 指定一个不存在的渠道 → 回落到首选
    fallback = find_source("miit", "vatsc", "does-not-exist")
    assert fallback is not None and fallback[2].available


def test_channel_sources_shape():
    found = find_source("nmpa", "medical_device")
    assert found is not None
    channel = found[1]
    ids = [s.id for s in channel.sources]
    assert "nmpa_device" in ids and "cq_credit" in ids
    payload = channel.as_dict()
    assert payload["source_id"] in ids
    assert payload["sources"] and all("auto" in s for s in payload["sources"])


def test_cache_key_is_stable_and_order_independent():
    a = make_key("miit_icp", "baidu.com", {"icp_type": "web", "pageNum": 1})
    b = make_key("miit_icp", "baidu.com", {"pageNum": 1, "icp_type": "web"})
    assert a == b
    assert a != make_key("miit_icp", "qq.com", {"icp_type": "web", "pageNum": 1})
    assert a != make_key("miit_icp", "baidu.com", {"icp_type": "app", "pageNum": 1})


def test_job_and_quick_share_cache_key():
    """作业通道的 params 为空时，靠 adapter.default_params() 补齐，键必须一致。"""
    adapter = MiitIcpAdapter()
    job_params = {**adapter.default_params(), **{}}
    quick_params = {**adapter.default_params(), **{"icp_type": "web"}, "pageNum": 1, "pageSize": 10}
    assert make_key("miit_icp", "baidu.com", job_params) == make_key(
        "miit_icp", "baidu.com", quick_params
    )
    assert adapter.default_params()["icp_type"] == "web"


def test_iso_adds_offset_to_naive_datetime():
    naive = datetime(2026, 12, 19, 10, 11, 3)
    assert iso(naive) == "2026-12-19T10:11:03+00:00"
    aware = datetime(2026, 12, 19, 10, 11, 3, tzinfo=UTC)
    assert iso(aware) == "2026-12-19T10:11:03+00:00"
    assert iso(None) is None


def test_elapsed_ms_handles_mixed_naive_and_aware():
    start = datetime(2026, 12, 19, 10, 11, 3)
    end = datetime(2026, 12, 19, 10, 11, 4, tzinfo=UTC)
    assert elapsed_ms(start, end) == 1000
    assert elapsed_ms(None, end) is None


def test_query_value_is_normalized_not_raw():
    """回归测试：发给源站的必须是归一化值。

    曾经把 ``https://www.qq.com/`` 原样发给上游，上游按"网站名"去找，必然 0 条，
    而用户看到的是"官方数据源查不到"——错在我们，不在上游。
    """
    target = parse_target("https://www.qq.com/")
    ctx = LookupContext(target=target, transport=None)  # type: ignore[arg-type]
    assert ctx.value == "https://www.qq.com/"
    assert ctx.query_value == "qq.com"


def test_query_value_falls_back_to_raw_when_normalized_empty():
    target = parse_target("baidu.com")
    ctx = LookupContext(target=target, transport=None)  # type: ignore[arg-type]
    assert ctx.query_value == "baidu.com"
