"""国家知识产权局「专利公布公告」适配器（实时查询，无需登录）。

实测（2026-12-21，入口 ``http://epub.cnipa.gov.cn/``，证据见
``docs/research/ip-sources.md`` 与 ``docs/research/shots/ip-epub-*.png``）：

**为什么选这个源**
1. 中国版权保护中心的软著公告已整站停机（页面写「服务器正在升级维护，如需查询公告信息,
   请扫描二维码，通过CPCC微平台查询」），登录版查询还要求"登记号 + 关键词"两个都填
   并挂腾讯防水墙 —— 软著这条口径没有可自动化的公开入口，v1 不做（详见报告）。
2. 专利这条：``pss-system.cponline.cnipa.gov.cn`` 的检索接口**必须登录**
   （``POST /api/pubsearch-app-tools/search/generalsearch/showAssociationalWord`` 返 401，
   页面跳 ``tysf.cponline.cnipa.gov.cn/am/#/user/login`` 统一身份认证）；
   ``ggfw.cnipa.gov.cn`` 的「权属信息查询」「权利人图谱分析」也都跳 SSO；
   ``ipdps.cnipa.gov.cn`` 是登录后才能下载的批量数据。
   **只有 epub 的公布公告查询是免登录、免验证码、可按名称检索的。**

**这个源怎么用**（都是抓包 + 实操出来的）
- 首页表单 ``<form method="post" id="indexForm" action="/Dxb/IndexQuery">``，输入框
  ``#searchStr``，按钮 ``form#indexForm button.sbtn``；提交后整页跳到
  ``/Dxb/IndexQuery``，返回服务端渲染的结果页（HTML 数字实体）。
- 检索语义是**多字段 OR 模糊匹配**：结果页回显的隐藏域会把同一个检索词同时塞进
  ``searchCatalogInfo.E71_73``(申请人) / ``.E72``(发明人) / ``.Ti``(名称) / ``.Abs``(摘要)
  / ``.Edz`` / ``.Edl``，且 ``isOr=True``。所以命中不代表"这家公司拥有"，
  **必须逐行核对申请人**（:func:`parse.applicant_matches`）。
- 只有第 1 页（默认每页 3 条）会取；总量用结果页的「共 N 页」推算，放在
  ``payload["total_pages"]``，不假装自己抓全了。
- 公布公告是**周批次**（页面自己列 ``2026.12.18 / 12.15 / 12.11 / 12.08 …每周二、周五``），
  所以"没有查到"的语义比"实时库"弱，``ttl_days=7``。

**坑（踩过，别重踩）**
1. **瑞数动态防护**：直接 HTTP 请求首页返回 202 + ``$_ts`` 挑战脚本，纯 ``curl_cffi``
   过不去；必须真浏览器会话。headless **可以**过，但要**至少两次导航**（第一次拿到挑战页，
   第二次才拿到真页面）——所以 :class:`_PageClient` 里是重试导航而不是一次 goto。
2. 浏览器过完后把 cookie 抠出来交给 HTTP 客户端**只能发一次**：第一次
   ``POST /Dxb/IndexQuery`` 成功（200，38KB），紧接着第二次同一个 cookie 就回到
   202/400。所以"桥一次、之后纯 HTTP"这条路在本源不成立，只能留在页面会话里。
3. ``/Dxb/AdvancedQuery``（高级查询，能精确按申请人查）**肉眼可点但程序必失败**：
   真实点击提交同样返回 ``400``、body 只有 6 字节。别在这上面花时间。
4. 正文是 HTML 数字实体（``&#x4E13;``），不 ``unescape`` 一个中文键都认不出来。
5. 申请人可多值：``华为技术有限公司;斯图加特大学``，比对要按分隔符拆开。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Protocol

from qualiquery.adapters.base import (
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.adapters.patent.parse import (
    PatentHit,
    ResultPage,
    applicant_matches,
    parse_result_page,
)
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.normalize import TargetKind, normalize_name
from qualiquery.net.transport import SourceBlocked, SourceUnavailable

#: 资质类别值。**``core/categories.py`` 里还没有这一项**，需要新增
#: ``PATENT = "patent"`` 与展示名「专利」；在那之前前端会显示原始字符串。
#: 之所以先写成模块常量而不是硬改枚举：改枚举会连带影响
#: ``all_categories()``（缺项面板、序列化器都读它），属于接线方的事。
PATENT = "patent"

BASE = "http://epub.cnipa.gov.cn"
INDEX_URL = f"{BASE}/Index"
RESULT_PATH = "/Dxb/IndexQuery"

#: 首页搜索框 / 查询按钮
SEARCH_INPUT = "#searchStr"
SEARCH_BUTTON = "form#indexForm button.sbtn"

#: 瑞数挑战下，一次 goto 常常只拿到挑战页；实测第 2 次才拿到真页面，留到 4 次余量。
NAV_ATTEMPTS = 4
#: 每次 goto 之后给挑战脚本的结算时间
SETTLE_MS = 4000
NAV_TIMEOUT_MS = 45_000
#: 点完查询到结果页的等待
RESULT_TIMEOUT_MS = 30_000


class QueryClient(Protocol):
    """页面会话里发一次检索，拿回结果页 HTML。"""

    async def search(self, term: str) -> str: ...


class _PageClient:
    def __init__(self, session: Any) -> None:
        self._session = session

    async def search(self, term: str) -> str:
        page = self._session.page

        ready = False
        for _ in range(NAV_ATTEMPTS):
            try:
                await page.goto(INDEX_URL, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
            except Exception:  # noqa: BLE001 — 挑战轮次的导航超时不算失败
                pass
            await page.wait_for_timeout(SETTLE_MS)
            try:
                if await page.locator(SEARCH_INPUT).count():
                    ready = True
                    break
            except Exception:  # noqa: BLE001
                continue
        if not ready:
            raise SourceBlocked(
                f"专利公布公告首页的瑞数挑战没有通过（重试 {NAV_ATTEMPTS} 次仍无搜索框）"
            )

        try:
            await page.fill(SEARCH_INPUT, term, timeout=15_000)
            await page.click(SEARCH_BUTTON, timeout=15_000)
            await page.wait_for_url(f"**{RESULT_PATH}*", timeout=RESULT_TIMEOUT_MS)
        except Exception as exc:  # noqa: BLE001
            raise SourceUnavailable(f"专利公布公告检索未完成：{exc}", detail=str(exc)[:200]) from exc

        # 结果页也是服务端渲染 + 实体编码，等内容稳定再取
        await page.wait_for_timeout(800)
        return await page.content()


@asynccontextmanager
async def _open_client(headless: bool = True) -> AsyncIterator[QueryClient]:
    """开一个已过瑞数挑战的页面会话。测试里替换本函数即可离线跑。"""
    from qualiquery.net import browser as browser_mod

    try:
        async with browser_mod.page_session(
            INDEX_URL,
            wait_ms=600,
            headless=headless,
            ready_js=None,
            ready_selector=SEARCH_INPUT,
        ) as session:
            yield _PageClient(session)
    except browser_mod.BrowserUnavailable as exc:
        raise SourceBlocked(
            "专利公布公告需要真浏览器会话过瑞数动态防护；未安装 Playwright/系统 Edge 时无法取数"
        ) from exc


class PatentAnnouncementAdapter(Adapter):
    id = "patent"
    label = "国家知识产权局 · 专利公布公告"
    categories = (PATENT,)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.ENTITY_NAME,)
    requires = frozenset({Capability.BROWSER})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 7
    caveats = (
        "按名称做关键词检索，源站是「申请人/发明人/名称/摘要」多字段 OR 模糊匹配；"
        "只保留申请人精确等于该名称的记录",
        "只取结果第 1 页（默认每页 3 条），页数在 payload.total_pages，不代表已抓全",
        "公布公告是周批次（每周二、周五更新），不是实时库；刚申请的可能还没公告",
        "公告只证明该专利文献已公开，不代表当前有效（年费/无效需查专利登记簿）",
        "源站有瑞数动态防护，需要 Playwright + 系统 Edge 的真浏览器会话；无验证码、无需登录",
    )
    auto_note = "可按企业全称自动查；须用工商全称，简称/字号无法精确匹配申请人"
    version = "1"

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        # 这里**故意用原样输入**而不是 ctx.query_value：
        # query_value 会把全角括号折成半角（``腾讯科技（深圳）`` → ``腾讯科技(深圳)``），
        # 而源站存的是全角写法，检索框本来也是按人手里粘进来的原文设计的。
        # 比对时才用归一化值（见下面的 normalize_name）。
        term = (ctx.value or "").strip()
        if not term:
            raise SourceUnavailable("查询内容为空，无法检索专利公布公告")
        async with _open_client() as client:
            page_html = await client.search(term)

        page = parse_result_page(page_html)
        if page.empty:
            # 显式负证据：源站 200 且明确说没有结果
            return []
        if not page.hits:
            raise SourceUnavailable(
                "专利公布公告返回了页面，但没有解析出任何结果行（可能站点改版）"
            )

        wanted = normalize_name(term)
        matched = [hit for hit in page.hits if applicant_matches(hit, wanted)]
        if not matched:
            # 模糊命中但申请人不是它 —— 不给结论，别把别家的专利算到它头上
            raise SourceUnavailable(
                f"关键词命中 {len(page.hits)} 条，但没有一条的申请人精确等于「{term}」；"
                "源站是多字段模糊匹配，无法据此认定该主体的专利"
            )

        ctx.log("patent：%s 命中 %d 条，申请人精确匹配 %d 条", term, len(page.hits), len(matched))
        return [self._draft(hit, page) for hit in matched]

    def _draft(self, hit: PatentHit, page: ResultPage) -> LicenseDraft:
        scope_bits = [bit for bit in (hit.kind, hit.name) if bit]
        if len(hit.applicants) > 1:
            scope_bits.append("申请人：" + "、".join(hit.applicants))
        return LicenseDraft(
            category=PATENT,
            license_no_raw=hit.pub_no or hit.app_no,
            scope=" · ".join(scope_bits) or None,
            # 公布≠有效：法律状态要查专利登记簿，这里不给假结论
            status=LicenseStatus.UNKNOWN,
            issued_at=hit.pub_date or None,
            expires_at=None,
            authority="国家知识产权局",
            confidence=0.95 if hit.pub_no else 0.8,
            payload={
                "patent_type": hit.kind,
                "title": hit.name,
                "pub_no": hit.pub_no,
                "pub_date": hit.pub_date,
                "app_no": hit.app_no,
                "app_date": hit.app_date,
                "applicants": list(hit.applicants),
                "inventor": hit.inventor,
                "ipc": hit.ipc,
                "total_pages": page.total_pages,
                "page_size": page.page_size,
                # 关键词命中量级，**不是**该主体的专利件数（源站是多字段 OR 匹配）
                "keyword_hit_estimate": page.keyword_hit_estimate,
                "source_url": f"{BASE}{RESULT_PATH}",
            },
        )


__all__ = ["PATENT", "PatentAnnouncementAdapter", "QueryClient", "parse_result_page"]
