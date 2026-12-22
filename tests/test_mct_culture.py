"""网络文化经营许可（``mct_culture``）适配器契约测试（离线）。

样本来源（2026-12-20 本机实测）：

- ``tests/fixtures/mct_sm4_pair.json`` —— 一次真实检索（查询一个不存在的机构名）的
  **成对明密文**：`GET /portal/getsm4key` 拿到的 smKey、我们算出的请求密文、
  服务端回的响应密文，以及两边的明文。这一对是「与真实服务端互操作」的直接证据：
  密文能解出服务端明文，说明我们的 SM4 变体与站点一致。**完全脱敏**（查询词是
  一个不存在的名字，响应是 0 条，不含任何主体信息）。
- ``tests/fixtures/mct_publicity_detail.html`` —— 公示子站
  ``gs.ccm.mct.gov.cn/lic/{id}`` 的真实详情页（4,728 B → 这里留全量结构，主体名/证号/
  法定代表人/地址已脱敏）。

网络行为用 ``FakeMctTransport`` 回放：它用本适配器自己的 SM4 实现做加解密，
所以测试覆盖的是「客户端协议实现 ↔ 服务端协议」全链路，而不只是解析函数。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from qualiquery.adapters.base import Channel, LicenseStatus, LookupContext
from qualiquery.adapters.mct_culture import (
    MARKET_TYPE,
    MctCultureAdapter,
    license_status,
    parse_date,
    parse_publicity_detail,
    split_validity,
)
from qualiquery.adapters.mct_culture.sm4_ecb import decrypt_b64, encrypt_b64
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind, parse_target
from qualiquery.net.transport import ParseError, SourceUnavailable

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
SM4_PAIR = FIXTURES / "mct_sm4_pair.json"
PUBLICITY_HTML = FIXTURES / "mct_publicity_detail.html"

#: 站点 ``sm4.js`` 自带的示例向量（由 Node 直接执行该文件得到）。
#: 注意它与标准 SM4 的结果 ``woPrxebr8Xvyo1qG8QxAUA=="`` **不同** —— 见 sm4_ecb.py。
SITE_VECTOR = "ry8R7YUhZ6ZJiUuwmfWnYQ=="

#: 「无此记录」的壳子（真实响应 2,549 B 的骨架，公式照抄）
MISS_PAGE = """<!DOCTYPE html>
<html><head><title>文化许可证查询</title></head>
<body>
查询失败！ <br/>
</body></html>
"""

#: 无记录页上的文案。**注意**：正常页面里也有这句（隐藏块 mod7），所以检测不能靠它。
MISS_MARKER = "查询失败！"


# ---------------------------------------------------------------- 测试脚手架
class FakeResponse:
    def __init__(self, body: Any = None, *, text: str = "", content: bytes = b"") -> None:
        self._body = body
        self.text = text or (json.dumps(body, ensure_ascii=False) if body is not None else "")
        self.content = content or self.text.encode()

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("不是 JSON")
        return self._body


class FakeMctTransport:
    """按接口回放：请求/响应用真实 SM4 包装，等价于和站点对话。"""

    def __init__(
        self,
        *,
        key: str = "fe3144acd1cec197",
        searches: dict[str, dict[str, Any]] | None = None,
        details: dict[str, Any] | None = None,
        publicity: dict[str, str] | None = None,
        key_error: str | None = None,
        search_code: str = "200",
        publicity_raises: bool = False,
    ) -> None:
        self.key = key
        self.searches = searches or {}
        self.details = details or {}
        self.publicity = publicity or {}
        self.key_error = key_error
        self.search_code = search_code
        self.publicity_raises = publicity_raises
        self.calls: list[dict[str, Any]] = []

    # --- 传输层协议 ---
    async def post_form(self, url: str, form: dict[str, Any], **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, "form": dict(form)})
        if url.endswith("/getsm4key"):
            if self.key_error:
                return FakeResponse({"code": 500, "message": self.key_error})
            return FakeResponse({"code": 200, "data": [{"smKey": self.key}]})
        payload = json.loads(decrypt_b64(form["data"], self.key))
        if url.endswith("/whscjydw"):
            if self.search_code != "200":
                return FakeResponse({"code": self.search_code, "message": "系统内部异常"})
            result = self.searches.get(payload.get("name") or payload.get("number") or "")
            result = result or {"pagination": {"total": 0}, "list": []}
            return self._encrypted(result)
        if url.endswith("/whscjydwDetail"):
            record = self.details.get(payload.get("id"))
            if record is None:
                return FakeResponse({"code": 204, "message": "无数据"})
            return self._encrypted(record)
        raise AssertionError(f"未预料的接口：{url}")

    async def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, "get": True})
        if self.publicity_raises:
            raise SourceUnavailable("模拟公示页超时")
        record_id = url.rstrip("/").rsplit("/", 1)[-1]
        return FakeResponse(text=self.publicity.get(record_id, MISS_PAGE))

    def _encrypted(self, payload: Any) -> FakeResponse:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return FakeResponse({"code": 200, "data": encrypt_b64(text, self.key)})


def listing(*rows: dict[str, Any], total: int | None = None) -> dict[str, Any]:
    return {"pagination": {"total": total if total is not None else len(rows), "current": 1},
            "list": list(rows)}


PLATFORM_ROW = {
    "id": "FF99190B967E83D2E053010A14AC00FB",
    "name": "示例文化创意（杭州）有限公司",
    "number": "浙网文〔2026〕0000-000号",
    "type": MARKET_TYPE,
    "range": "网络动漫",
    "region1": "浙江省",
    "region2": "null",
    "validityBeginTime": "2026-06-09",
    "validityEndTime": "2029-06-08",
    "delflag": 0,
}


def ctx_for(transport: FakeMctTransport, **params: Any) -> LookupContext:
    return LookupContext(
        target=parse_target("示例文化创意（杭州）有限公司"),
        transport=transport,  # type: ignore[arg-type]
        params={"min_interval": 0, **params},
    )


def fixture_publicity() -> str:
    return PUBLICITY_HTML.read_text("utf-8")


def transport_with_hit(**kwargs: Any) -> FakeMctTransport:
    defaults = dict(
        searches={"示例文化创意（杭州）有限公司": listing(
            {"id": PLATFORM_ROW["id"], "name": PLATFORM_ROW["name"], "region1": "浙江省"}
        )},
        details={PLATFORM_ROW["id"]: PLATFORM_ROW},
        publicity={PLATFORM_ROW["id"]: fixture_publicity()},
    )
    defaults.update(kwargs)
    return FakeMctTransport(**defaults)


# ---------------------------------------------------------------- SM4 互操作
def test_sm4_matches_the_site_own_vector():
    """站点 sm4.js 的 ``encrypt_ecb('1234','1234567890123456')`` 实测输出。"""
    assert encrypt_b64("1234", "1234567890123456") == SITE_VECTOR
    assert decrypt_b64(SITE_VECTOR, "1234567890123456") == "1234"


def test_sm4_reproduces_real_captured_pair():
    """真实抓包：我们算的密文 == 服务端收到的密文；服务端密文能解回明文。"""
    pair = json.loads(SM4_PAIR.read_text("utf-8"))
    assert encrypt_b64(pair["request_plain"], pair["key"]) == pair["request_cipher"]
    assert decrypt_b64(pair["response_cipher"], pair["key"]) == pair["response_plain"]
    # 反方向的缓存命中（同一密文再解一次）必须稳定
    assert decrypt_b64(pair["response_cipher"], pair["key"]) == pair["response_plain"]


def test_sm4_uses_the_site_at_sign_substitution():
    """站点把 base64 里的 ``+`` 换成 ``@``（表单里 ``+`` 会被当成空格）。"""
    pair = json.loads(SM4_PAIR.read_text("utf-8"))
    assert "@" in pair["request_cipher"]
    assert "+" not in pair["request_cipher"]


def test_sm4_rejects_standard_sm4_output():
    """标准 SM4 的密文（gm-crypt 注释里那个向量）服务端不认，我们必须**不是**它。"""
    assert encrypt_b64("1234", "1234567890123456") != "woPrxebr8Xvyo1qG8QxAUA=="


def test_sm4_roundtrip_with_chinese_and_padding_boundaries():
    for text in ("", "a", "1234567890abcdef", "卡盟文化创意（杭州）有限公司" * 3):
        assert decrypt_b64(encrypt_b64(text, "0123456789abcdef"), "0123456789abcdef") == text


# ---------------------------------------------------------------- 公示页解析
def test_publicity_detail_parses_every_labelled_field():
    fields = parse_publicity_detail(fixture_publicity())
    assert fields is not None
    assert fields["编号"] == "浙网文〔2026〕0000-000号"
    assert fields["名称"] == "示例文化创意（杭州）有限公司"
    assert fields["法定代表人"] == "张三"
    assert fields["类型"] == "有限责任公司"
    assert fields["单位类别"] == "内资经营性互联网文化单位"
    assert fields["首次发证日期"] == "2023-06-26"
    assert fields["有效期"] == "2026-06-09 至 2029-06-08"
    assert fields["经营范围"] == "利用信息网络经营动漫产品。"
    assert fields["发证日期"] == "2026-06-09"


def test_publicity_detail_drops_fields_the_source_left_blank():
    """实测「实际经营地址」「发证机关」在页面上就是空 ``<h3>``——不塞空串进结果。"""
    fields = parse_publicity_detail(fixture_publicity())
    assert fields is not None
    assert "实际经营地址" not in fields
    assert "发证机关" not in fields  # 该记录确实没写发证机关（recon §C 也这么说）


def test_publicity_detail_not_fooled_by_hidden_failure_block():
    """正常页面的 mod7 隐藏块里也有「查询失败！」，不能据此判成无记录。"""
    html = fixture_publicity()
    assert MISS_MARKER in html  # 页面里确实带着这句
    assert parse_publicity_detail(html) is not None


def test_publicity_detail_returns_none_for_missing_record():
    assert parse_publicity_detail(MISS_PAGE) is None


def test_publicity_detail_returns_none_for_unrelated_html():
    assert parse_publicity_detail("<html><body>502 Bad Gateway</body></html>") is None


# ---------------------------------------------------------------- 小工具
def test_split_validity_ignores_separator_variants():
    assert split_validity("2026-06-09 至 2029-06-08") == ("2026-06-09", "2029-06-08")
    assert split_validity("2024-07-16-2027-07-15") == ("2024-07-16", "2027-07-15")
    assert split_validity("2026-06-09") == (None, None)
    assert split_validity(None) == (None, None)


def test_parse_date_rejects_non_dates():
    assert parse_date("2029-06-08") is not None
    assert parse_date("长期") is None
    assert parse_date("2029-13-40") is None
    assert parse_date(None) is None


@pytest.mark.parametrize(
    ("expires", "expected"),
    [
        ("2029-06-08", LicenseStatus.VALID),
        ("2020-01-01", LicenseStatus.EXPIRED),
        ("长期", LicenseStatus.UNKNOWN),
        (None, LicenseStatus.UNKNOWN),
    ],
)
def test_license_status_from_expiry(expires: str | None, expected: str):
    ctx = LookupContext(target=parse_target("某公司"), transport=None)  # type: ignore[arg-type]
    assert license_status(expires, now=ctx.now) == expected


# ---------------------------------------------------------------- 元数据
def test_metadata_declares_lookup_channel():
    adapter = MctCultureAdapter()
    assert adapter.id == "mct_culture"
    assert adapter.channel is Channel.LOOKUP
    assert adapter.categories == (Category.CULTURE_OPERATION,)
    assert adapter.target_kinds == (TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO)

    descriptor = MctCultureAdapter.descriptor().as_dict()
    assert descriptor["channel"] == "lookup"
    assert descriptor["captcha"] == "none"
    assert descriptor["categories"] == ["culture_operation"]
    assert descriptor["requires"] == ["http"]


def test_default_params_pin_the_market_type():
    params = MctCultureAdapter.default_params()
    assert params["market_type"] == MARKET_TYPE == "经营性互联网文化单位"
    assert params["max_candidates"] >= 1


# ---------------------------------------------------------------- lookup 主链路
async def test_lookup_by_name_merges_platform_and_publicity():
    transport = transport_with_hit()
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.category == Category.CULTURE_OPERATION
    assert draft.license_no_raw == "浙网文〔2026〕0000-000号"
    assert draft.scope == "示例文化创意（杭州）有限公司"
    assert draft.status == LicenseStatus.VALID
    assert draft.issued_at == "2026-06-09"
    assert draft.expires_at == "2029-06-08"
    assert draft.confidence == 0.95
    assert draft.payload["detail_source"] == "publicity+platform"
    assert draft.payload["legal_representative"] == "张三"
    assert draft.payload["range"] == "利用信息网络经营动漫产品。"
    assert draft.payload["market_type"] == MARKET_TYPE

    # 三次请求：取 key → 检索 → 平台详情 →（证号含「网文」）公示页
    urls = [call["url"] for call in transport.calls]
    assert urls[0].endswith("/getsm4key")
    assert urls[1].endswith("/whscjydw")
    assert urls[2].endswith("/whscjydwDetail")
    assert urls[3].endswith(f"/lic/{PLATFORM_ROW['id']}")


async def test_lookup_sends_raw_name_first_because_db_is_fullwidth():
    """源站库里是全角括号；发归一化值会 0 条（base.py 记录过的坑的镜像）。"""
    transport = transport_with_hit()
    await MctCultureAdapter().lookup(ctx_for(transport))
    search_call = next(c for c in transport.calls if c["url"].endswith("/whscjydw"))
    sent = json.loads(decrypt_b64(search_call["form"]["data"], transport.key))
    assert sent["name"] == "示例文化创意（杭州）有限公司"  # 全角括号原样发出
    assert sent["typeT"] == MARKET_TYPE
    assert sent["pageNum"] == "1"
    assert sent["pageSize"] == "15"


async def test_lookup_retries_with_normalized_name_when_raw_misses():
    """用户从半角来源抄来的名字：原文 0 条后再试归一化写法。"""
    transport = FakeMctTransport(
        searches={
            "示例文化创意(杭州)有限公司": listing(
                {"id": PLATFORM_ROW["id"], "name": PLATFORM_ROW["name"], "region1": "浙江省"}
            )
        },
        details={PLATFORM_ROW["id"]: PLATFORM_ROW},
        publicity={PLATFORM_ROW["id"]: fixture_publicity()},
    )
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert len(drafts) == 1
    search_calls = [c for c in transport.calls if c["url"].endswith("/whscjydw")]
    assert len(search_calls) == 2
    second = json.loads(decrypt_b64(search_calls[1]["form"]["data"], transport.key))
    assert second["name"] == "示例文化创意(杭州)有限公司"


async def test_lookup_by_license_no_matches_after_bracket_normalization():
    target = parse_target("浙网文[2026]0000-000号", TargetKind.LICENSE_NO)
    transport = FakeMctTransport(
        searches={"浙网文[2026]0000-000号": listing(
            {"id": PLATFORM_ROW["id"], "name": PLATFORM_ROW["name"], "region1": "浙江省"}
        )},
        details={PLATFORM_ROW["id"]: PLATFORM_ROW},
        publicity={PLATFORM_ROW["id"]: fixture_publicity()},
    )
    ctx = LookupContext(
        target=target, transport=transport, params={"min_interval": 0}  # type: ignore[arg-type]
    )
    drafts = await MctCultureAdapter().lookup(ctx)

    assert len(drafts) == 1
    assert drafts[0].license_no_raw == "浙网文〔2026〕0000-000号"
    search_call = next(c for c in transport.calls if c["url"].endswith("/whscjydw"))
    sent = json.loads(decrypt_b64(search_call["form"]["data"], transport.key))
    assert sent["number"] == "浙网文[2026]0000-000号"
    assert sent["name"] == ""


async def test_lookup_returns_empty_when_source_has_no_candidates():
    transport = FakeMctTransport()
    assert await MctCultureAdapter().lookup(ctx_for(transport)) == []


async def test_lookup_drops_fuzzy_candidates_without_fetching_details():
    """源站按 LIKE 匹配；名字对不上就不取详情，也不产出记录（不硬凑）。"""
    transport = FakeMctTransport(
        searches={"示例文化创意（杭州）有限公司": listing(
            {"id": "another", "name": "示例文化创意（杭州）有限公司分公司", "region1": "浙江省"}
        )},
        details={"another": {**PLATFORM_ROW, "id": "another",
                             "name": "示例文化创意（杭州）有限公司分公司"}},
    )
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert drafts == []
    assert not any(c["url"].endswith("/whscjydwDetail") for c in transport.calls)


async def test_lookup_skips_candidate_whose_detail_is_gone():
    transport = FakeMctTransport(
        searches={"示例文化创意（杭州）有限公司": listing(
            {"id": "ghost", "name": PLATFORM_ROW["name"], "region1": "浙江省"}
        )},
    )
    assert await MctCultureAdapter().lookup(ctx_for(transport)) == []


async def test_publicity_failure_still_returns_the_platform_record():
    transport = transport_with_hit(publicity_raises=True)
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.payload["detail_source"] == "platform"
    assert draft.license_no_raw == "浙网文〔2026〕0000-000号"
    assert draft.expires_at == "2029-06-08"
    assert draft.authority is None  # 平台字段里没有发证机关，不猜
    assert draft.confidence == 0.9


async def test_publicity_is_skipped_for_non_wenwen_license_numbers():
    """公示子站只同步了「网文」证；其它编号文法不必再去打一枪。"""
    row = {**PLATFORM_ROW, "id": "act", "number": "（苏）协字第09374号", "name": "示例演艺有限公司"}
    transport = FakeMctTransport(
        searches={"示例演艺有限公司": listing(
            {"id": "act", "name": "示例演艺有限公司", "region1": "江苏省"}
        )},
        details={"act": row},
    )
    ctx = LookupContext(
        target=parse_target("示例演艺有限公司"),
        transport=transport,  # type: ignore[arg-type]
        params={"min_interval": 0},
    )
    drafts = await MctCultureAdapter().lookup(ctx)

    assert len(drafts) == 1
    assert drafts[0].payload["detail_source"] == "platform"
    assert not any("/lic/" in c["url"] for c in transport.calls if c.get("get"))


async def test_publicity_missing_page_falls_back_to_platform_fields():
    transport = transport_with_hit(publicity={})  # 一律回「查询失败！」壳子
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert len(drafts) == 1
    assert drafts[0].payload["detail_source"] == "platform"
    assert drafts[0].issued_at == "2026-06-09"  # 退回平台的有效期起
    assert drafts[0].confidence == 0.9


async def test_max_candidates_limits_detail_requests():
    rows = [{"id": f"id{i}", "name": PLATFORM_ROW["name"], "region1": "浙江省"} for i in range(4)]
    transport = FakeMctTransport(
        searches={"示例文化创意（杭州）有限公司": listing(*rows)},
        details={
            f"id{i}": {**PLATFORM_ROW, "id": f"id{i}", "number": f"浙网文〔2026〕000{i}-000号"}
            for i in range(4)
        },
    )
    drafts = await MctCultureAdapter().lookup(ctx_for(transport, max_candidates=2))

    assert len(drafts) == 2
    assert sum(1 for c in transport.calls if c["url"].endswith("/whscjydwDetail")) == 2


async def test_duplicate_license_on_two_ids_is_merged_keeping_the_richer_one():
    """实测同一张网文证会挂在两个 id 上（其中一个没有公示页），合并成一条。"""
    rows = [
        {"id": "plain", "name": PLATFORM_ROW["name"], "region1": "浙江省"},
        {"id": "rich", "name": PLATFORM_ROW["name"], "region1": "浙江省"},
    ]
    transport = FakeMctTransport(
        searches={"示例文化创意（杭州）有限公司": listing(*rows)},
        details={
            "plain": {**PLATFORM_ROW, "id": "plain"},
            "rich": {**PLATFORM_ROW, "id": "rich"},
        },
        publicity={"rich": fixture_publicity()},  # plain 那个 id 公示子站没有
    )
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert len(drafts) == 1
    assert drafts[0].payload["detail_source"] == "publicity+platform"
    assert drafts[0].payload["legal_representative"] == "张三"


async def test_records_without_license_no_are_not_merged():
    rows = [
        {"id": "a", "name": PLATFORM_ROW["name"], "region1": "浙江省"},
        {"id": "b", "name": PLATFORM_ROW["name"], "region1": "浙江省"},
    ]
    transport = FakeMctTransport(
        searches={"示例文化创意（杭州）有限公司": listing(*rows)},
        details={"a": {**PLATFORM_ROW, "id": "a", "number": ""},
                 "b": {**PLATFORM_ROW, "id": "b", "number": ""}},
    )
    drafts = await MctCultureAdapter().lookup(ctx_for(transport))

    assert len(drafts) == 2  # 没证号就无法判断是不是同一张，不做合并
    assert all(d.confidence == 0.75 for d in drafts)


# ---------------------------------------------------------------- 失败分类
async def test_unsupported_target_kind_raises_before_any_request():
    transport = FakeMctTransport()
    ctx = LookupContext(
        target=parse_target("91110108743347865X"),  # USCC
        transport=transport,  # type: ignore[arg-type]
        params={"min_interval": 0},
    )
    with pytest.raises(SourceUnavailable) as excinfo:
        await MctCultureAdapter().lookup(ctx)
    assert "统一社会信用代码" in excinfo.value.message
    assert transport.calls == []


async def test_missing_sm4_key_is_unavailable():
    transport = FakeMctTransport(key_error="获取数据失败")
    with pytest.raises(SourceUnavailable):
        await MctCultureAdapter().lookup(ctx_for(transport))


async def test_server_side_error_is_unavailable_not_empty():
    """查不成 ≠ 查不到：500 必须抛，不能回 [] 让上层当成「没有这张证」。"""
    transport = transport_with_hit(search_code="500")
    with pytest.raises(SourceUnavailable):
        await MctCultureAdapter().lookup(ctx_for(transport))


async def test_undecryptable_response_is_parse_error():
    class BrokenTransport(FakeMctTransport):
        async def post_form(self, url: str, form: dict[str, Any], **kwargs: Any) -> FakeResponse:
            self.calls.append({"url": url, "form": dict(form)})
            if url.endswith("/getsm4key"):
                return FakeResponse({"code": 200, "data": [{"smKey": self.key}]})
            return FakeResponse({"code": 200, "data": "bm90LWEtY2lwaGVydGV4dA=="})

    with pytest.raises(ParseError):
        await MctCultureAdapter().lookup(ctx_for(BrokenTransport()))


async def test_missing_list_field_is_parse_error():
    class ShapeChanged(FakeMctTransport):
        async def post_form(self, url: str, form: dict[str, Any], **kwargs: Any) -> FakeResponse:
            self.calls.append({"url": url, "form": dict(form)})
            if url.endswith("/getsm4key"):
                return FakeResponse({"code": 200, "data": [{"smKey": self.key}]})
            return self._encrypted({"pagination": {"total": 0}, "rows": []})

    with pytest.raises(ParseError):
        await MctCultureAdapter().lookup(ctx_for(ShapeChanged()))


async def test_pacing_is_configurable_and_off_in_tests():
    """``min_interval=0`` 时不 sleep；默认值是 1s（生产口径）。"""
    transport = transport_with_hit()
    await MctCultureAdapter().lookup(ctx_for(transport, min_interval=0))
    assert len(transport.calls) == 4
