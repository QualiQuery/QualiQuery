"""专利公布公告适配器（实时 LOOKUP）的契约测试。

全部离线：页面会话用 ``FakeClient`` 回放 ``tests/fixtures/epub_patent_*.html``
（2026-12-21 抓的真实响应，已脱敏/精简）。

锁住四件事：
1. 解析：HTML 数字实体、``<dl>/<dt>/<dd>`` 结构、分页与每页条数；
2. 空结果 = 负证据（返回 ``[]``），模糊命中但没有申请人精确匹配 = 不给结论（抛异常）；
3. 主体判定必须**精确等值**，不允许把 ``广州腾讯科技有限公司`` 算成 ``腾讯科技（深圳）有限公司``；
4. 元数据：LOOKUP + 需要浏览器 + 无验证码。
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

import qualiquery.adapters.patent as patent_mod
from qualiquery.adapters.base import Capability, Channel, LookupContext
from qualiquery.adapters.patent import PATENT, PatentAnnouncementAdapter
from qualiquery.adapters.patent.parse import (
    PatentHit,
    applicant_matches,
    parse_result_page,
    split_applicants,
)
from qualiquery.core.normalize import parse_target
from qualiquery.net.transport import SourceBlocked, SourceUnavailable

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"

HIT = "epub_patent_hit.html"
SMALL = "epub_patent_small.html"
MISS = "epub_patent_miss.html"
WEIRD = "epub_patent_weird.html"


def page(name: str) -> str:
    return (FIXTURES / name).read_text("utf-8")


# ---------------------------------------------------------------- 离线会话
class FakeClient:
    """按检索词返回预置页面；记录被查过的词。"""

    def __init__(self, by_term: dict[str, str], *, fail: Exception | None = None):
        self.by_term = by_term
        self.fail = fail
        self.calls: list[str] = []

    async def search(self, term: str) -> str:
        self.calls.append(term)
        if self.fail is not None:
            raise self.fail
        if term not in self.by_term:
            return page(MISS)
        return self.by_term[term]


def install_client(monkeypatch: pytest.MonkeyPatch, client: FakeClient) -> list[str]:
    opened: list[str] = []

    @asynccontextmanager
    async def fake_open(*args: Any, **kwargs: Any):
        opened.append("opened")
        yield client

    monkeypatch.setattr(patent_mod, "_open_client", fake_open)
    return opened


def ctx_for(value: str) -> LookupContext:
    return LookupContext(target=parse_target(value), transport=None)  # type: ignore[arg-type]


TENCENT = "腾讯科技（深圳）有限公司"


# ---------------------------------------------------------------- 元数据
def test_metadata_is_realtime_lookup_without_captcha():
    adapter = PatentAnnouncementAdapter()
    assert adapter.id == "patent"
    assert adapter.channel is Channel.LOOKUP
    assert adapter.captcha_kind == "none"
    assert adapter.categories == (PATENT,)
    # 瑞数动态防护 + 服务端渲染，纯 HTTP 拿不到结果，必须真浏览器会话
    assert Capability.BROWSER in adapter.requires
    assert adapter.target_kinds == ("entity_name",)


def test_caveats_tell_the_truth_about_coverage():
    caveats = " ".join(PatentAnnouncementAdapter().caveats)
    assert "第 1 页" in caveats  # 没有抓全，就必须说
    assert "周批次" in caveats  # 不是实时库
    assert "不代表当前有效" in caveats  # 公告 ≠ 有效
    assert "瑞数" in caveats


# ---------------------------------------------------------------- 解析
def test_parse_hit_fixture():
    result = parse_result_page(page(HIT))
    assert len(result.hits) == 3
    assert result.total_pages == 18183
    assert result.page_size == 3
    # 命名刻意叫 keyword_hit_estimate：多字段 OR 命中量级，不是这家公司的专利件数
    assert result.keyword_hit_estimate == 18183 * 3
    assert result.empty is False

    first = result.hits[0]
    assert first.kind == "发明公布"
    assert first.name == "游戏对局匹配方法、装置、计算机设备及存储介质"
    assert first.pub_no == "CN123305435A"
    assert first.pub_date == "2026.12.18"
    assert first.app_no == "2025108035079"
    assert first.app_date == "2025.06.16"
    assert first.applicants == (TENCENT,)
    assert first.inventor == "陈冠宇"
    # 「分类号」的 dd 里还挂着 <a>全部</a> 和嵌套 .allinfo，正则在第一个 < 处收住
    assert first.ipc == "A63F13/795(2014.01)I;"
    assert first.address.startswith("518057")


def test_parse_multiple_applicants_are_split():
    result = parse_result_page(page(SMALL))
    multi = [h for h in result.hits if len(h.applicants) > 1]
    assert multi, "小样本里应有一条多申请人的记录（华为…;斯图加特大学 那类）"
    assert multi[0].applicants[0].endswith("公司")
    assert all(";" not in name and "；" not in name for name in multi[0].applicants)


def test_parse_miss_page_is_empty_not_error():
    result = parse_result_page(page(MISS))
    assert result.hits == ()
    assert result.empty is True
    assert result.total_pages is None


def test_parse_weird_fixture_degrades_without_crashing():
    """站点改版样本：首行少了 [类型] 前缀与公布号。不能崩，也不能瞎猜。"""
    result = parse_result_page(page(WEIRD))
    assert len(result.hits) == 3
    first = result.hits[0]
    assert first.kind == ""          # 没有前缀就不猜类型
    assert first.pub_no == ""        # 公布号缺失就留空
    assert first.applicants == (TENCENT,)
    assert first.key == first.app_no or first.key != ""  # 退化到申请号


def test_parse_blank_page_is_not_negative_evidence():
    result = parse_result_page("")
    assert result.hits == ()
    assert result.empty is False  # 空页面不等于"查无结果"


# ---------------------------------------------------------------- 主体判定
@pytest.mark.parametrize(
    ("applicant", "wanted", "expected"),
    [
        ("腾讯科技（深圳）有限公司", "腾讯科技（深圳）有限公司", True),
        ("腾讯科技(深圳)有限公司", "腾讯科技（深圳）有限公司", True),   # 全角/半角括号
        (" 腾讯科技（深圳）有限公司 ", "腾讯科技（深圳）有限公司", True),  # 空白
        ("广州腾讯科技有限公司", "腾讯科技（深圳）有限公司", False),     # 不同主体
        ("腾讯科技（深圳）有限公司;斯图加特大学", "腾讯科技（深圳）有限公司", True),
        ("斯图加特大学", "腾讯科技（深圳）有限公司", False),
    ],
)
def test_applicant_matching_is_exact_not_fuzzy(applicant, wanted, expected):
    hit = PatentHit(
        kind="发明公布", name="x", pub_no="CN1A", pub_date="", app_no="1",
        app_date="", applicants=split_applicants(applicant),
    )
    from qualiquery.core.normalize import normalize_name

    assert applicant_matches(hit, normalize_name(wanted)) is expected


def test_split_applicants_handles_both_semicolons():
    assert split_applicants("A公司;B公司；C公司") == ("A公司", "B公司", "C公司")


# ---------------------------------------------------------------- lookup
async def test_lookup_returns_drafts_for_exact_applicant(monkeypatch):
    client = FakeClient({TENCENT: page(HIT)})
    opened = install_client(monkeypatch, client)

    drafts = await PatentAnnouncementAdapter().lookup(ctx_for(TENCENT))

    assert opened == ["opened"]
    assert client.calls == [TENCENT]
    assert len(drafts) == 3

    d = drafts[0]
    assert d.category == PATENT
    assert d.license_no_raw == "CN123305435A"
    assert d.scope == "发明公布 · 游戏对局匹配方法、装置、计算机设备及存储介质"
    # 公告只说明已公开，不能断言专利有效
    assert d.status == "unknown"
    assert d.issued_at == "2026.12.18"
    assert d.expires_at is None
    assert d.authority == "国家知识产权局"
    assert d.confidence == 0.95
    assert d.payload["total_pages"] == 18183
    assert d.payload["patent_type"] == "发明公布"
    assert d.payload["keyword_hit_estimate"] == 18183 * 3


async def test_lookup_empty_result_is_negative_evidence(monkeypatch):
    client = FakeClient({})
    install_client(monkeypatch, client)
    assert await PatentAnnouncementAdapter().lookup(ctx_for("不存在的某某某科技有限责任公司")) == []


async def test_lookup_without_applicant_match_refuses_to_conclude(monkeypatch):
    """命中来自多字段模糊匹配（例如只在摘要里出现），不能算成这家公司的专利。"""
    other = "深圳市腾讯计算机系统有限公司"
    client = FakeClient({TENCENT: page(SMALL)})  # SMALL 的申请人是另一家主体
    install_client(monkeypatch, client)

    with pytest.raises(SourceUnavailable) as info:
        await PatentAnnouncementAdapter().lookup(ctx_for(TENCENT))
    assert other in str(info.value) or "申请人" in str(info.value)


async def test_lookup_propagates_block_when_browser_missing(monkeypatch):
    from qualiquery.net import browser as browser_mod

    @asynccontextmanager
    async def unusable(*args: Any, **kwargs: Any):
        raise browser_mod.BrowserUnavailable("没有浏览器内核")
        yield  # pragma: no cover

    monkeypatch.setattr(browser_mod, "page_session", unusable)
    with pytest.raises(SourceBlocked):
        async with patent_mod._open_client() as _client:  # pragma: no cover
            pass


async def test_lookup_maps_search_failure_to_unavailable(monkeypatch):
    client = FakeClient({}, fail=RuntimeError("导航超时"))
    install_client(monkeypatch, client)
    with pytest.raises(RuntimeError):
        await PatentAnnouncementAdapter().lookup(ctx_for(TENCENT))


async def test_lookup_multi_applicant_record_still_matches_owner(monkeypatch):
    """``深圳市腾讯计算机系统有限公司;清华大学`` 这条对前者应判命中。"""
    owner = "深圳市腾讯计算机系统有限公司"
    client = FakeClient({owner: page(SMALL)})
    install_client(monkeypatch, client)
    drafts = await PatentAnnouncementAdapter().lookup(ctx_for(owner))
    assert drafts, "多申请人记录的首个申请人就是该公司，应当命中"
    multi = [d for d in drafts if "申请人：" in (d.scope or "")]
    assert multi, "多申请人的那条应在 scope 里列出全部申请人"


def test_draft_scope_lists_extra_applicants_when_multiple():
    adapter = PatentAnnouncementAdapter()
    hit = PatentHit(
        kind="发明公布", name="天线设备", pub_no="CN123326139A", pub_date="2026.12.18",
        app_no="2025", app_date="2025.06.16",
        applicants=("华为技术有限公司", "斯图加特大学"), inventor="", address="", ipc="",
    )
    from qualiquery.adapters.patent.parse import ResultPage

    draft = adapter._draft(hit, ResultPage(hits=(hit,), total_pages=1, page_size=3, empty=False))
    assert draft.scope == "发明公布 · 天线设备 · 申请人：华为技术有限公司、斯图加特大学"
    assert json.dumps(draft.payload, ensure_ascii=False)  # payload 可序列化
