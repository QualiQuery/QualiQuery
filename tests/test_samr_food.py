"""食品生产/经营许可（``samr_food``）契约测试（离线）。

样本来源：2026-12-20 对甘肃省市场监管局行政许可审批系统的真实查询响应
（``POST http://36.142.16.101:8093/Cert/FoodProduction/List.aspx``，
条件 ``txtOrgName=琪军``），见 ``tests/fixtures/samr_food_gansu_search.html``：
`__VIEWSTATE` 已截短，表头/数据行/字段值都是原始字节。

详情页样本（``GET …/Detail.aspx?CertId=…``，同一份记录）：

- ``samr_food_gansu_detail.html`` —— CertId=1312，1 条品种明细；
- ``samr_food_gansu_detail_multi.html`` —— 另一张证书，2 条品种明细。

脱敏只动身份信息（企业名 / 信用代码 / 法定代表人 / 住所 / 发证机关），
``span id``、表格结构、日期、分类、品种明细文本都是原始字节。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from qualiquery.adapters.base import Channel, LicenseStatus, LookupContext
from qualiquery.adapters.samr_food import (
    DATASETS,
    DEFAULT_DETAIL_LIMIT,
    GANSU_LIST,
    SamrFoodAdapter,
    detail_entry,
    detail_limit,
    hidden_fields,
    parse_result_table,
    pick_field,
    postback_form,
    result_row_htmls,
    status_of,
)
from qualiquery.adapters.samr_food._detail import parse_detail
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind, parse_target
from qualiquery.net.transport import ParseError, SourceUnavailable

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "samr_food_gansu_search.html"
DETAIL_FIXTURE = FIXTURE.with_name("samr_food_gansu_detail.html")
DETAIL_MULTI_FIXTURE = FIXTURE.with_name("samr_food_gansu_detail_multi.html")
EMPTY_TABLE = """<html><body><form><input type="hidden" name="__VIEWSTATE" value="abc" /></form>
<table class="am-table"><tr>
<td>序号</td><td>生产者名称</td><td>生产地址</td><td>许可证编号</td>
<td>发证日期</td><td>有效期至</td><td>操作</td></tr></table></body></html>"""


def fixture_html() -> str:
    return FIXTURE.read_text("utf-8")


def detail_html() -> str:
    return DETAIL_FIXTURE.read_text("utf-8")


def detail_multi_html() -> str:
    return DETAIL_MULTI_FIXTURE.read_text("utf-8")


# ---------------------------------------------------------------- 元数据
def test_metadata_matches_contract():
    adapter = SamrFoodAdapter()
    assert adapter.id == "samr_food"
    assert adapter.channel is Channel.LOOKUP
    assert adapter.categories == (Category.FOOD_PRODUCTION, Category.FOOD_BUSINESS)

    d = SamrFoodAdapter.descriptor().as_dict()
    assert d["channel"] == "lookup"
    assert sorted(d["categories"]) == ["food_business", "food_production"]
    # 甘肃这一档是纯 HTTP、无验证码
    assert d["requires"] == ["http"]
    assert d["captcha"] == "none"


def test_default_dataset_is_production():
    assert SamrFoodAdapter.default_params() == {
        "dataset": "production",
        "detail_limit": DEFAULT_DETAIL_LIMIT,
    }
    assert set(DATASETS) == {"production", "business"}
    assert DATASETS["production"][0] == Category.FOOD_PRODUCTION
    assert DATASETS["business"][0] == Category.FOOD_BUSINESS


# ---------------------------------------------------------------- 字段选择
@pytest.mark.parametrize(
    ("raw", "kind", "field"),
    [
        ("某某食品有限公司", TargetKind.ENTITY_NAME, "txtOrgName"),
        ("91620100MA71XXXX2J", TargetKind.USCC, "txtUSCC"),
    ],
)
def test_pick_field_by_target_kind(raw: str, kind: TargetKind, field: str):
    target = parse_target(raw, kind)
    assert pick_field(target) == (field, target.normalized)


def test_pick_field_for_license_no():
    target = parse_target("SC10262262600207", TargetKind.LICENSE_NO)
    field, value = pick_field(target)
    assert field == "txtCertNO"
    assert value == "SC10262262600207"


# ---------------------------------------------------------------- 解析
def test_hidden_fields_reads_viewstate():
    fields = hidden_fields(fixture_html())
    assert "__VIEWSTATE" in fields
    assert "__VIEWSTATEGENERATOR" in fields
    assert fields["tm_id"] == "7"
    assert fields["node_id"] == "GKzjj"


def test_parse_result_table_from_real_response():
    rows = parse_result_table(fixture_html())
    assert len(rows) == 1
    assert rows[0] == {
        "seq": "1",
        "producer": "文县琪军油橄榄开发有限责任公司",
        "address": "甘肃省陇南市文县临江镇寨子村",
        "license_no": "SC10262262600207",
        "issued_at": "2026-12-18",
        "expires_at": "2031-12-17",
    }


def test_parse_result_table_ignores_search_form_table():
    # 页面上三张表：检索表单（标签里也有"生产者名称"）、分页条、结果表。
    # 传进来的样本里第一张表就是检索表单——必须只认带完整表头的那张。
    rows = parse_result_table(fixture_html())
    assert all(row["license_no"].startswith("SC") for row in rows)


def test_parse_result_table_empty_result_is_empty_list():
    assert parse_result_table(EMPTY_TABLE) == []


def test_parse_result_table_without_result_table_raises():
    with pytest.raises(ParseError):
        parse_result_table("<html><body><p>系统维护中</p></body></html>")


# ---------------------------------------------------------------- 状态判定
@pytest.mark.parametrize(
    ("expires", "today", "expected"),
    [
        ("2031-12-17", "2026-12-20", LicenseStatus.VALID),
        ("2026-12-17", "2026-12-20", LicenseStatus.EXPIRED),
        ("2026-12-20", "2026-12-20", LicenseStatus.VALID),  # 当天仍有效
        ("", "2026-12-20", LicenseStatus.UNKNOWN),
        (None, "2026-12-20", LicenseStatus.UNKNOWN),
        ("长期", "2026-12-20", LicenseStatus.UNKNOWN),  # 不认识的写法不猜
    ],
)
def test_status_of(expires: Any, today: str, expected: str):
    assert status_of(expires, today) == expected


# ---------------------------------------------------------------- lookup 编排
class FakeResponse:
    def __init__(self, text: str, status: int = 200, url: str = "") -> None:
        self.text = text
        self.status = status
        self.ok = 200 <= status < 300
        self.url = url


class FakeTransport:
    """按请求性质分流：GET 列表页 / POST 检索 / POST 详情回发 / GET 详情页。

    ``posts`` 只记**检索**提交（没有 ``__EVENTTARGET`` 的那些），详情回发单独记在
    ``detail_posts`` —— 这样"检索只发一次"这类断言不用跟着详情改写。
    """

    def __init__(self, *, get_text: str | None = None, post_text: str | None = None,
                 post_status: int = 200, detail_text: str | None = None,
                 detail_status: int = 200, detail_error: Exception | None = None) -> None:
        self.get_text = get_text if get_text is not None else fixture_html()
        self.post_text = post_text if post_text is not None else fixture_html()
        self.post_status = post_status
        self.detail_text = detail_text if detail_text is not None else detail_html()
        self.detail_status = detail_status
        self.detail_error = detail_error
        self.gets: list[dict[str, Any]] = []
        self.posts: list[dict[str, Any]] = []
        self.detail_posts: list[dict[str, Any]] = []

    async def get(self, url: str, **kwargs: Any) -> FakeResponse:
        if "Detail.aspx" in url:
            if self.detail_error is not None:
                raise self.detail_error
            return FakeResponse(self.detail_text, self.detail_status, url=url)
        self.gets.append({"url": url, **kwargs})
        return FakeResponse(self.get_text)

    async def post_form(self, url: str, form: dict[str, Any], **kwargs: Any) -> FakeResponse:
        if form.get("__EVENTTARGET"):
            self.detail_posts.append({"url": url, "form": form, **kwargs})
            if self.detail_error is not None:
                raise self.detail_error
            detail_url = "http://36.142.16.101:8093/Cert/FoodProduction/Detail.aspx?CertId=1312"
            return FakeResponse(self.detail_text, self.detail_status, url=detail_url)
        self.posts.append({"url": url, "form": form, **kwargs})
        return FakeResponse(self.post_text, self.post_status)


def ctx_for(transport: FakeTransport, target: str, kind: TargetKind | None = None,
            **params: Any) -> LookupContext:
    return LookupContext(
        target=parse_target(target, kind) if kind else parse_target(target),
        transport=transport,  # type: ignore[arg-type]
        params=params,
    )


async def test_lookup_posts_viewstate_and_target_field():
    transport = FakeTransport()
    # detail_limit=0：这条测的是**列表层**约定，别让详情请求混进断言
    drafts = await SamrFoodAdapter().lookup(
        ctx_for(transport, "文县琪军油橄榄开发有限责任公司", detail_limit=0)
    )

    assert len(transport.gets) == 1
    assert transport.gets[0]["url"] == GANSU_LIST
    assert len(transport.posts) == 1
    form = transport.posts[0]["form"]
    assert form["__VIEWSTATE"]
    assert form["tm_id"] == "7" and form["node_id"] == "GKzjj"
    assert form["txtOrgName"] == "文县琪军油橄榄开发有限责任公司"
    assert form["Button1"] == "查  询"
    # 三个检索框只能填一个，其余必须显式清空
    assert form["txtUSCC"] == "" and form["txtCertNO"] == ""
    assert transport.detail_posts == []

    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.category == Category.FOOD_PRODUCTION
    assert draft.license_no_raw == "SC10262262600207"
    assert draft.scope == "文县琪军油橄榄开发有限责任公司"
    assert draft.issued_at == "2026-12-18"
    assert draft.expires_at == "2031-12-17"
    assert draft.status == LicenseStatus.VALID
    assert draft.authority is None  # 不补详情时列表没有发证机关列，不猜
    assert draft.payload["dataset"] == "production"
    assert "detail_failed" not in draft.payload


async def test_lookup_by_uscc_fills_uscc_field():
    transport = FakeTransport()
    await SamrFoodAdapter().lookup(ctx_for(transport, "91620100MA71XXXX2J", TargetKind.USCC))
    form = transport.posts[0]["form"]
    assert form["txtUSCC"] == "91620100MA71XXXX2J"
    assert form["txtOrgName"] == ""


async def test_lookup_by_license_no_fills_cert_field():
    transport = FakeTransport()
    await SamrFoodAdapter().lookup(ctx_for(transport, "SC10262262600207", TargetKind.LICENSE_NO))
    assert transport.posts[0]["form"]["txtCertNO"] == "SC10262262600207"


async def test_lookup_missing_viewstate_is_parse_error():
    transport = FakeTransport(get_text="<html><body>站点维护中</body></html>")
    with pytest.raises(ParseError) as excinfo:
        await SamrFoodAdapter().lookup(ctx_for(transport, "某食品有限公司"))
    assert "__VIEWSTATE" in str(excinfo.value)
    assert transport.posts == []


async def test_lookup_non_200_is_unavailable():
    transport = FakeTransport(post_status=503)
    with pytest.raises(SourceUnavailable):
        await SamrFoodAdapter().lookup(ctx_for(transport, "某食品有限公司"))


async def test_lookup_empty_result_is_empty_list():
    transport = FakeTransport(post_text=EMPTY_TABLE)
    assert await SamrFoodAdapter().lookup(ctx_for(transport, "不存在的企业")) == []


async def test_business_dataset_refuses_instead_of_returning_empty():
    transport = FakeTransport()
    with pytest.raises(SourceUnavailable) as excinfo:
        await SamrFoodAdapter().lookup(ctx_for(transport, "某餐饮有限公司", dataset="business"))
    message = str(excinfo.value)
    assert "拼图" in message and "loginCode" in message
    # 拒绝时不许发任何请求——否则用户会以为"查过了没有"
    assert transport.gets == [] and transport.posts == []


async def test_unknown_dataset_is_unavailable():
    transport = FakeTransport()
    with pytest.raises(SourceUnavailable):
        await SamrFoodAdapter().lookup(ctx_for(transport, "某公司", dataset="nope"))
    assert transport.gets == []


async def test_expired_license_maps_to_expired():
    # 有效期以详情页（证书口径）为准，所以列表与详情两边都要改成过期
    expired_html = fixture_html().replace("2031-12-17", "2020-01-01")
    expired_detail = detail_html().replace("2031-12-17", "2020-01-01")
    transport = FakeTransport(post_text=expired_html, detail_text=expired_detail)
    drafts = await SamrFoodAdapter().lookup(ctx_for(transport, "文县琪军油橄榄开发有限责任公司"))
    assert drafts[0].status == LicenseStatus.EXPIRED
    assert drafts[0].expires_at == "2020-01-01"


# ---------------------------------------------------------------- 详情页解析
def test_parse_detail_from_real_response():
    detail = parse_detail(detail_html())
    assert detail["producer"] == "某某食品有限公司"
    assert detail["uscc"] == "91620000MA71AB2C3D"
    assert detail["legal_representative"] == "张某"
    assert detail["domicile"] == "甘肃省某某市某某县某某镇某某村"
    assert detail["production_address"] == "甘肃省某某市某某县某某镇某某村"
    assert detail["food_category"] == "食用油、油脂及其制品"
    assert detail["license_no"] == "SC10262262600207"
    assert detail["authority"] == "某某县市场监督管理局"
    assert detail["issued_at"] == "2026-12-18"
    assert detail["expires_at"] == "2031-12-17"
    assert detail["products"] == [
        {
            "category": "食用油、油脂及其制品",
            "code": "0201",
            "name": "食用植物油",
            "detail": "特级初榨橄榄油",
        }
    ]


def test_parse_detail_multi_product_rows():
    detail = parse_detail(detail_multi_html())
    assert detail["license_no"] == "SC12462012200348"
    assert detail["food_category"] == "糕点"
    assert [item["code"] for item in detail["products"]] == ["2401", "2402"]
    assert detail["products"][1]["name"] == "冷加工糕点"
    assert detail["products"][0]["detail"].startswith("1.烘烤类糕点")


def test_parse_detail_blank_fields_are_absent():
    """空值不进解析结果（上层据此把 authority 留 None）；一条都认不出才算改版。"""
    html = detail_html()
    html = html.replace(
        '<span id="lblIssueOrg">某某县市场监督管理局</span>', '<span id="lblIssueOrg"></span>'
    )
    html = html.replace('<span id="lblLegalPerson">张某</span>', '<span id="lblLegalPerson"></span>')
    detail = parse_detail(html)
    assert "authority" not in detail
    assert "legal_representative" not in detail
    assert detail["uscc"] and detail["products"]

    with pytest.raises(ParseError):
        parse_detail("<html><body><p>系统维护中</p></body></html>")


def test_parse_detail_falls_back_to_label_cells():
    """站点把 span id 改名了也还能取到值（按左侧标签格认）。"""
    html = detail_html().replace('id="lblIssueOrg"', 'id="lblIssueOrgan"')
    assert parse_detail(html)["authority"] == "某某县市场监督管理局"


def test_detail_entry_reads_postback_target():
    """列表行里没有详情 URL，只有 __doPostBack；站点改成直链时也要认。"""
    html = fixture_html()
    row_htmls = result_row_htmls(html)
    assert len(row_htmls) == len(parse_result_table(html)) == 1
    assert detail_entry(row_htmls[0], base_url="http://example.gov.cn") == {
        "postback": "rptList$ctl00$lbtnView",
        "url": None,
    }

    direct = '<td><a href="Detail.aspx?CertId=1312">查看</a></td>'
    assert detail_entry(
        direct, base_url="http://example.gov.cn/Cert/FoodProduction/List.aspx"
    ) == {
        "postback": None,
        "url": "http://example.gov.cn/Cert/FoodProduction/Detail.aspx?CertId=1312",
    }
    # 认不出就别猜 ctlNN：错一行就把别家的证挂到用户头上
    assert detail_entry("<td>查看</td>", base_url="http://example.gov.cn") == {
        "postback": None,
        "url": None,
    }


def test_postback_form_never_carries_the_submit_button():
    """回发体里带上 Button1 服务端就当"又查了一次"，只会回列表页——这是踩过的坑。"""
    hidden = {**hidden_fields(fixture_html()), "Button1": "查  询"}
    form = postback_form(
        hidden,
        target="rptList$ctl00$lbtnView",
        search={"txtOrgName": "琪军", "txtUSCC": "", "txtCertNO": ""},
    )
    assert form["__EVENTTARGET"] == "rptList$ctl00$lbtnView"
    assert form["__EVENTARGUMENT"] == ""
    assert "Button1" not in form
    assert form["__VIEWSTATE"] == hidden["__VIEWSTATE"]
    assert form["tm_id"] == "7" and form["node_id"] == "GKzjj"
    assert form["txtOrgName"] == "琪军"


def test_detail_limit_param_is_coerced_and_clamped():
    assert detail_limit({}) == DEFAULT_DETAIL_LIMIT
    assert detail_limit({"detail_limit": None}) == DEFAULT_DETAIL_LIMIT
    assert detail_limit({"detail_limit": 0}) == 0
    assert detail_limit({"detail_limit": "2"}) == 2
    assert detail_limit({"detail_limit": -1}) == 0
    assert detail_limit({"detail_limit": 999}) == 10
    with pytest.raises(SourceUnavailable):
        detail_limit({"detail_limit": "abc"})


# ---------------------------------------------------------------- 详情补齐编排
async def test_lookup_enriches_payload_from_detail():
    transport = FakeTransport()
    drafts = await SamrFoodAdapter().lookup(ctx_for(transport, "文县琪军油橄榄开发有限责任公司"))

    # 结果只有 1 条，默认 detail_limit=3 → 只回发 1 次
    assert len(transport.detail_posts) == 1
    body = transport.detail_posts[0]["form"]
    assert body["__EVENTTARGET"] == "rptList$ctl00$lbtnView"
    assert body["__EVENTARGUMENT"] == ""
    # 回发体里绝不能带 Button1：带上服务端就当"又按了一次查询"，只回列表页（踩过的坑）
    assert "Button1" not in body
    assert body["__VIEWSTATE"] == hidden_fields(fixture_html())["__VIEWSTATE"]
    assert body["txtOrgName"] == "文县琪军油橄榄开发有限责任公司"

    draft = drafts[0]
    assert draft.authority == "某某县市场监督管理局"
    assert draft.confidence == 0.95
    # 列表优先：主体 / 地址 / 证号仍然是查询命中的那一行
    assert draft.scope == "文县琪军油橄榄开发有限责任公司"
    payload = draft.payload
    assert payload["address"] == "甘肃省陇南市文县临江镇寨子村"
    assert payload["uscc"] == "91620000MA71AB2C3D"
    assert payload["legal_representative"] == "张某"
    assert payload["domicile"] == "甘肃省某某市某某县某某镇某某村"
    assert payload["food_category"] == "食用油、油脂及其制品"
    assert payload["products"][0]["code"] == "0201"
    assert payload["product_summary"] == [
        "食用油、油脂及其制品 / 0201 / 食用植物油 / 特级初榨橄榄油"
    ]
    assert payload["detail_url"].endswith("Detail.aspx?CertId=1312")
    assert "detail_failed" not in payload


async def test_lookup_detail_failure_degrades_to_list_fields():
    transport = FakeTransport(detail_error=SourceUnavailable("详情页超时"))
    drafts = await SamrFoodAdapter().lookup(ctx_for(transport, "文县琪军油橄榄开发有限责任公司"))

    assert len(drafts) == 1
    draft = drafts[0]
    # 列表字段一个都不许丢
    assert draft.license_no_raw == "SC10262262600207"
    assert draft.scope == "文县琪军油橄榄开发有限责任公司"
    assert draft.status == LicenseStatus.VALID
    assert draft.issued_at == "2026-12-18" and draft.expires_at == "2031-12-17"
    # 详情没取到：不猜发证机关，只记失败标记
    assert draft.authority is None
    assert draft.payload["detail_failed"] is True
    assert "uscc" not in draft.payload and "products" not in draft.payload
    assert draft.confidence == 0.92


async def test_lookup_detail_with_mismatched_license_is_dropped():
    """回发按 ctlNN 取行，万一错位：证号对不上就整条详情丢掉，不挂别家的证。"""
    transport = FakeTransport(detail_text=detail_multi_html())  # 证号是另一张证书
    drafts = await SamrFoodAdapter().lookup(ctx_for(transport, "文县琪军油橄榄开发有限责任公司"))
    assert drafts[0].authority is None
    assert drafts[0].payload["detail_failed"] is True


def multi_row_fixture(count: int = 3) -> str:
    """把单行样本复制成多行（行号 / 证号 / 回发目标各不相同），用来测 detail_limit。"""
    html = fixture_html()
    template = result_row_htmls(html)[0]
    start = html.find(template)
    rows = []
    for index in range(count):
        # 第 0 行保留原证号（详情样本就是它），其余换成各不相同的证号
        license_no = "SC10262262600207" if index == 0 else f"SC1026226260021{index}"
        rows.append(
            "<tr>"
            + template.replace(">1<", f">{index + 1}<")
            .replace("SC10262262600207", license_no)
            .replace("rptList$ctl00$lbtnView", f"rptList$ctl{index:02d}$lbtnView")
            .replace("rptList_ctl00_lbtnView", f"rptList_ctl{index:02d}_lbtnView")
            + "</tr>"
        )
    return html[:start] + "\n".join(rows) + html[start + len(template) :]


async def test_lookup_detail_limit_controls_request_count():
    html = multi_row_fixture(3)
    assert len(parse_result_table(html)) == 3

    # 只补 1 条：3 条记录都在，但只有 1 次详情回发
    transport = FakeTransport(post_text=html)
    drafts = await SamrFoodAdapter().lookup(
        ctx_for(transport, "文县琪军油橄榄开发有限责任公司", detail_limit=1)
    )
    assert len(drafts) == 3
    assert len(transport.detail_posts) == 1
    assert transport.detail_posts[0]["form"]["__EVENTTARGET"] == "rptList$ctl00$lbtnView"
    assert drafts[0].authority == "某某县市场监督管理局"
    # 没补的保持列表字段，且不标失败（压根没去取）
    assert drafts[1].authority is None and "detail_failed" not in drafts[1].payload

    # 补 2 条：回发目标逐行不同
    transport = FakeTransport(post_text=html)
    drafts = await SamrFoodAdapter().lookup(
        ctx_for(transport, "文县琪军油橄榄开发有限责任公司", detail_limit=2)
    )
    assert [post["form"]["__EVENTTARGET"] for post in transport.detail_posts] == [
        "rptList$ctl00$lbtnView",
        "rptList$ctl01$lbtnView",
    ]
    # 第 2 行的证号与详情样本对不上 → 详情降级，但记录仍在
    assert drafts[1].payload["detail_failed"] is True
    assert drafts[2].authority is None

    # 0：一条都不补
    transport = FakeTransport(post_text=html)
    await SamrFoodAdapter().lookup(
        ctx_for(transport, "文县琪军油橄榄开发有限责任公司", detail_limit=0)
    )
    assert transport.detail_posts == []
