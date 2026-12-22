"""广电节目制作经营许可（``nrta_radio_tv``）适配器契约测试（离线）。

样本来源（2026-12-20 本机实测）：

- ``tests/fixtures/nrta_column.json`` —— 栏目「节目制作机构」的 CMS build 接口真实响应
  （``GET /api-gateway/jpaas-publish-server/front/page/build/unit?...&pageId=35``），
  这里保留前 5 条通告的原始 HTML 片段，标题/路径/日期都是真的（政务通告标题）。
- ``tests/fixtures/nrta_article.html`` —— 通告页 ``art/2026/1/5/art_35_72263.html`` 的真实
  头部与附件锚点（附件是那份 396,228 B 的 xlsx）。
- ``tests/fixtures/nrta_roster.xlsx`` —— 名录附件**同结构**样本：真实的标题行、
  「（截至2025年12月31日）」行、四列表头，5 行数据已脱敏（机构名/信用代码/证号换掉）。

网络行为用 ``FakeNrtaTransport`` 回放，测试不联网。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from qualiquery.adapters.base import Channel, LicenseStatus, LookupContext
from qualiquery.adapters.nrta_radio_tv import (
    COLUMN_ID,
    ROSTER_SUFFIX,
    NrtaRadioTvAdapter,
    build_url,
    index_key,
    is_roster_article,
    parse_article,
    parse_article_list,
    parse_as_of,
    parse_roster_xlsx,
    roster_attachments,
)
from qualiquery.core.categories import Category
from qualiquery.core.normalize import Target, TargetKind
from qualiquery.net.transport import ParseError, SourceUnavailable

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
COLUMN_JSON = FIXTURES / "nrta_column.json"
ARTICLE_HTML = FIXTURES / "nrta_article.html"
ROSTER_XLSX = FIXTURES / "nrta_roster.xlsx"

ARTICLE_URL = "https://weihu.nrta.gov.cn/art/2026/1/5/art_35_72263.html"
OLD_ARTICLE_URL = "https://weihu.nrta.gov.cn/art/2022/1/6/art_35_59148.html"
FILE_URL = (
    "https://weihu.nrta.gov.cn/api-gateway/jpaas-web-server/front/document/file-download"
    "?fileUrl=/cms_files/jcms1/web1/site/attach/0/e2cd135d4a604a4fa6957c13a113048e.xlsx"
)

#: 2022 那期的真实附件是 ``.xls``（openpyxl 读不了），整篇文章因此被跳过
OLD_ARTICLE_HTML = """<html><head>
<meta name="ArticleTitle" content="在京中央单位及其直属机构广播电视节目制作经营许可证持证单位名录（截至2021年12月）">
<meta name="PubDate" content="2022-01-06 10:00">
</head><body>
<div><p><a href="/api-gateway/jpaas-web-server/front/document/file-download?fileUrl=/cms_files/jcms1/web1/site/attach/0/c40ec0ea31c24a16b382b17b6af1218c.xls"><img src="/cms_files/default/module/jslib/icons/excel.png" />在京中央单位…名录（截至2021年12月）.xls</a></p></div>
</body></html>
"""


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


class FakeNrtaTransport:
    def __init__(
        self,
        *,
        column: Any = None,
        articles: dict[str, str] | None = None,
        files: dict[str, bytes] | None = None,
        column_text: str | None = None,
    ) -> None:
        self._column = column if column is not None else json.loads(COLUMN_JSON.read_text("utf-8"))
        self._column_text = column_text
        self.articles = articles if articles is not None else {
            ARTICLE_URL: ARTICLE_HTML.read_text("utf-8"),
            OLD_ARTICLE_URL: OLD_ARTICLE_HTML,
        }
        self.files = files if files is not None else {FILE_URL: ROSTER_XLSX.read_bytes()}
        self.calls: list[str] = []

    async def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append(url)
        if "page/build/unit" in url:
            if self._column_text is not None:
                return FakeResponse(text=self._column_text)
            return FakeResponse(self._column)
        if "/art/" in url:
            return FakeResponse(text=self.articles.get(url, "<html></html>"))
        if "file-download" in url:
            return FakeResponse(content=self.files.get(url, b""))
        raise AssertionError(f"未预料的 URL：{url}")


def ctx_for(transport: FakeNrtaTransport, **params: Any) -> LookupContext:
    return LookupContext(
        target=Target(TargetKind.ENTITY_NAME, "nrta", "nrta"),
        transport=transport,  # type: ignore[arg-type]
        params={"min_interval": 0, **params},
    )


async def collect(adapter: NrtaRadioTvAdapter, transport: FakeNrtaTransport, **params: Any):
    return [draft async for draft in adapter.refresh(params.pop("cursor", None), ctx_for(transport, **params))]


# ---------------------------------------------------------------- 元数据
def test_metadata_declares_index_channel():
    adapter = NrtaRadioTvAdapter()
    assert adapter.id == "nrta_radio_tv"
    assert adapter.channel is Channel.INDEX
    assert adapter.categories == (Category.RADIO_TV_PRODUCTION,)
    assert adapter.target_kinds == (
        TargetKind.ENTITY_NAME,
        TargetKind.LICENSE_NO,
        TargetKind.USCC,
    )

    descriptor = NrtaRadioTvAdapter.descriptor().as_dict()
    assert descriptor["channel"] == "index"
    assert descriptor["captcha"] == "none"
    assert descriptor["categories"] == ["radio_tv_production"]


def test_caveats_state_the_coverage_limit():
    """覆盖面的坑必须写在元数据里：名录只有在京中央单位，省局发的证不在里面。"""
    text = " ".join(NrtaRadioTvAdapter().caveats)
    assert "在京中央单位" in text
    assert "省局" in text


# ---------------------------------------------------------------- 栏目列表
def test_build_url_carries_the_cms_parameters():
    url = build_url(page=2, size=50)
    assert "parseType=bulidstatic" in url
    assert f"pageId={COLUMN_ID}" in url
    assert "tplSetId=kUG4nE27cuIkcmTGVHUdh" in url
    assert "%22pageNo%22%3A2" in url and "%22pageSize%22%3A50" in url


def test_parse_article_list_reads_all_five_notices():
    html = json.loads(COLUMN_JSON.read_text("utf-8"))["data"]["html"]
    items = parse_article_list(html)

    assert len(items) == 5
    assert items[0]["path"] == "/art/2026/1/5/art_35_72263.html"
    assert items[0]["date"] == "2026-01-05"
    assert "持证单位名录" in items[0]["title"]
    assert all(item["date"].count("-") == 2 for item in items)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        (
            "在京中央单位及其直属机构《广播电视节目制作经营许可证》持证单位名录（截至2025年12月31日）",
            True,
        ),
        ("在京中央单位及其直属机构广播电视节目制作经营许可证持证单位名录（截至2021年12月）", True),
        # 换证工作的通知：没有名录表，不该被当成数据源
        ("总局办公厅关于做好2019年度《广播电视节目制作经营许可证》和《电视剧制作许可证（甲种）》换证工作的通知", False),
        # 业绩审核通知：标题里也有「持证」，但没有名录
        ("国家新闻出版广电总局办公厅关于开展广播电视节目制作经营机构和《电视剧制作许可证（甲种）》持证机构2017年度业绩审核工作有关事宜的通知", False),
        ("总局关于2017年度全国《电视剧制作许可证（甲种）》、《广播电视节目制作经营许可证》机构情况的通告", True),
        ("关于开展网络视听节目内容审核的通知", False),
        ("", False),
    ],
)
def test_roster_article_filter(title: str, expected: bool):
    assert is_roster_article(title) is expected


def test_roster_filter_selects_only_notices_that_actually_carry_a_list():
    """五条通告里：两期名录 + 一条「机构情况的通告」入选；换证通知/业绩审核通知落选。"""
    html = json.loads(COLUMN_JSON.read_text("utf-8"))["data"]["html"]
    picked = [item for item in parse_article_list(html) if is_roster_article(item["title"])]
    assert [item["path"] for item in picked] == [
        "/art/2026/1/5/art_35_72263.html",
        "/art/2022/1/6/art_35_59148.html",
        "/art/2017/5/16/art_35_37902.html",
    ]


# ---------------------------------------------------------------- 通告页
def test_parse_article_extracts_title_date_and_attachment():
    meta = parse_article(ARTICLE_HTML.read_text("utf-8"))

    assert "持证单位名录" in meta["title"]
    assert meta["published_at"] == "2026-11-11 11:19"
    assert len(meta["attachments"]) == 1
    attachment = meta["attachments"][0]
    assert attachment["ext"] == ROSTER_SUFFIX
    assert attachment["url"] == FILE_URL
    assert attachment["url"].startswith("https://weihu.nrta.gov.cn/")


def test_roster_attachments_keeps_only_xlsx():
    article = parse_article(OLD_ARTICLE_HTML)
    assert article["attachments"][0]["ext"] == ".xls"
    assert roster_attachments(article) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("（截至2025年12月31日）", "2025-12-31"),
        ("（截至2021年12月）", "2021-12-01"),
        ("截至2024年3月5日 持证单位名录", "2024-03-05"),
        ("持证单位名录", None),
        (None, None),
    ],
)
def test_parse_as_of(text: str | None, expected: str | None):
    assert parse_as_of(text) == expected


# ---------------------------------------------------------------- 名录 xlsx
def test_parse_roster_xlsx_reads_the_real_layout():
    records, meta = parse_roster_xlsx(ROSTER_XLSX.read_bytes())

    assert len(records) == 5
    assert meta["as_of"] == "2025-12-31"
    assert meta["header"] == ["序号", "机构名称", "统一社会信用代码", "机构许可证号"]
    assert meta["columns"] == ["license_no", "name", "seq", "uscc"]
    assert "在京中央单位" in meta["preamble"][0]

    assert records[0] == {
        "seq": "1",
        "name": "示例气象传媒集团有限责任公司",
        "uscc": "91110108XXXXXXXXXX",
        "license_no": "（广媒）字第00001号",
    }


def test_parse_roster_xlsx_rejects_non_xlsx():
    with pytest.raises(ParseError):
        parse_roster_xlsx(b"<html>not a workbook</html>")


def test_parse_roster_xlsx_requires_a_header_row(tmp_path: Path):
    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["一些标题", None])
    sheet.append(["A公司", "B号"])
    path = tmp_path / "bad.xlsx"
    workbook.save(path)

    with pytest.raises(ParseError) as excinfo:
        parse_roster_xlsx(path.read_bytes())
    assert "表头" in excinfo.value.message


# ---------------------------------------------------------------- refresh 主链路
async def test_refresh_yields_roster_records():
    transport = FakeNrtaTransport()
    adapter = NrtaRadioTvAdapter()
    drafts = await collect(adapter, transport, max_articles=1)

    assert len(drafts) == 5
    first = drafts[0]
    assert first.category == Category.RADIO_TV_PRODUCTION
    assert first.license_no_raw == "（广媒）字第00001号"
    assert first.scope == "示例气象传媒集团有限责任公司"
    assert first.status == LicenseStatus.VALID
    # 名录不带有效期/发证机关：留 None，不编
    assert first.issued_at is None and first.expires_at is None and first.authority is None
    assert first.payload["batch"] == "nrta:2025-12-31"
    assert first.payload["as_of"] == "2025-12-31"
    assert first.payload["uscc"] == "91110108XXXXXXXXXX"
    assert first.payload["source_url"] == ARTICLE_URL
    assert drafts[4].payload["seq"] == "5"

    # 三次请求：栏目列表 → 通告页 → 附件
    assert transport.calls[0].startswith("https://weihu.nrta.gov.cn/api-gateway/jpaas-publish-server")
    assert transport.calls[1] == ARTICLE_URL
    assert transport.calls[2] == FILE_URL
    assert adapter.progress is None  # 全部跑完，续跑点清空


async def test_refresh_respects_max_records_and_keeps_resume_point():
    transport = FakeNrtaTransport()
    adapter = NrtaRadioTvAdapter()
    drafts = await collect(adapter, transport, max_articles=1, max_records=2)

    assert len(drafts) == 2
    assert adapter.progress == "/art/2026/1/5/art_35_72263.html"


async def test_refresh_skips_xls_roster_without_failing():
    """2022 那期是 .xls：整篇跳过，不抛异常，也不产出半条记录。"""
    transport = FakeNrtaTransport()
    adapter = NrtaRadioTvAdapter()
    drafts = await collect(adapter, transport, cursor="/art/2026/1/5/art_35_72263.html", max_articles=1)

    assert drafts == []
    assert transport.calls[1] == OLD_ARTICLE_URL  # 确实去看了那一期
    assert len(transport.calls) == 2  # 没有去下 .xls


async def test_refresh_only_walks_two_articles_by_default():
    transport = FakeNrtaTransport()
    await collect(NrtaRadioTvAdapter(), transport)
    article_calls = [url for url in transport.calls if "/art/" in url]
    assert article_calls == [ARTICLE_URL, OLD_ARTICLE_URL]


async def test_refresh_ignores_unknown_cursor_and_restarts():
    transport = FakeNrtaTransport()
    drafts = await collect(NrtaRadioTvAdapter(), transport, cursor="/art/1970/1/1/art_35_1.html", max_articles=1)
    assert len(drafts) == 5
    assert transport.calls[0].startswith("https://weihu.nrta.gov.cn/api-gateway")


async def test_refresh_without_roster_articles_is_a_no_op():
    payload = {
        "code": "200",
        "data": {"html": '<ul class="news-list"><li><a href="/art/2026/1/1/art_35_1.html" '
                         'title="关于开展网络视听节目内容审核的通知">x<span>2026-01-01</span></a></li></ul>'},
    }
    transport = FakeNrtaTransport(column=payload)
    assert await collect(NrtaRadioTvAdapter(), transport) == []
    assert len(transport.calls) == 1


# ---------------------------------------------------------------- 失败分类
async def test_column_api_error_is_unavailable():
    transport = FakeNrtaTransport(column={"code": "500", "message": "系统繁忙"})
    with pytest.raises(SourceUnavailable):
        await collect(NrtaRadioTvAdapter(), transport)


async def test_column_api_non_json_is_parse_error():
    transport = FakeNrtaTransport(column_text="<html>502 Bad Gateway</html>")
    with pytest.raises(ParseError):
        await collect(NrtaRadioTvAdapter(), transport)


async def test_column_api_missing_html_is_parse_error():
    transport = FakeNrtaTransport(column={"code": "200", "data": {}})
    with pytest.raises(ParseError):
        await collect(NrtaRadioTvAdapter(), transport)


async def test_empty_attachment_download_is_unavailable():
    transport = FakeNrtaTransport(files={})
    with pytest.raises(SourceUnavailable):
        await collect(NrtaRadioTvAdapter(), transport, max_articles=1)


async def test_lookup_does_not_touch_network():
    adapter = NrtaRadioTvAdapter()
    transport = FakeNrtaTransport()
    with pytest.raises(SourceUnavailable) as excinfo:
        await adapter.lookup(ctx_for(transport))
    assert "索引型" in excinfo.value.message
    assert transport.calls == []


# ---------------------------------------------------------------- 索引键
def test_index_key_pairs_normalized_name_with_license_no():
    draft = NrtaRadioTvAdapter._to_draft(
        {"name": "示例（北京）传媒有限公司", "license_no": "（广媒）字第00001号"},
        batch="nrta:2025-12-31",
        article="t",
        as_of="2025-12-31",
        published_at=None,
        source_url=ARTICLE_URL,
    )
    entity, number = index_key(draft)
    assert entity == "示例(北京)传媒有限公司"  # 归一化只动括号与空白
    # 归一化还会剥掉尾部「号」字（与 normalize_license_no 同口径）
    assert number == "(广媒)字第00001"
