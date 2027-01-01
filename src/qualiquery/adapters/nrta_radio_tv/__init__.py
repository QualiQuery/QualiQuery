"""广播电视节目制作经营许可证（广电总局）索引渠道（INDEX）。

数据源是**年度持证单位名录 XLSX**，不是查询接口——总局这侧没有可用的实时检索：

- 第三方文章流传的「总局政务服务平台许可查询」入口 `zw.nrta.gov.cn`
  （福建省局 2026 年便民清单里也这么写）实测**域名不解析**：DNS 无记录，HTTP/HTTPS 都连不上；
- 实际在跑的政务服务平台是 `zwfw.nrta.gov.cn`（302 → `/gd-portal/`），壳子 4 KB，
  模块按路由懒加载，公开的许可信息查询模块在页面里找不到入口。

所以走 INDEX。链路（全部实测）：

1. 栏目页 `weihu.nrta.gov.cn/col/col35/index.html`（「节目制作机构」）本身是 JS 骨架，
   正文由 CMS 的 build 接口现拼，得直接打这个接口::

       GET /api-gateway/jpaas-publish-server/front/page/build/unit
           ?parseType=bulidstatic&webId=1&tplSetId=kUG4nE27cuIkcmTGVHUdh
           &pageType=column&tagId=当前栏目_内容&editType=null&pageId=35
           &paramJson={"pageNo":1,"pageSize":100}
       → {"code":"200","data":{"html":"<ul class=\"news-list\">…<a href=\"/art/…\">…"}}

2. 通告页（例 `art/2026/1/5/art_35_72263.html`，9.8 KB）里有附件链接::

       <a href="/api-gateway/jpaas-web-server/front/document/file-download?fileUrl=/cms_files/…/xxx.xlsx">

3. 下载那个 xlsx（实测 396,228 B，标准 xlsx；`302` 到 `/cms_files/…` 后 200）。

**覆盖面要说清**：名录标题是《在京中央单位及其直属机构〈广播电视节目制作经营许可证〉
持证单位名录》，实测只有 **97 家**（2025-12-31 快照）。省局发的证不在这份文件里
（全国量级看省局的数据开放，如湖北省广电局那份年发证 2000+ 条的 XML），所以本源的定位是
「中央单位权威名录」，**不是全国全量**——写进 caveats，别让调用方把「查不到」读成「没证」。

文件格式按年份漂移：2026 版是 `.xlsx`；2022 那期是 `.xls`（19.9 KB 的 2019 那期干脆没有
附件、是正文通知）。`.xls` openpyxl 读不了，**跳过并留日志**——换来的是不引入
pandas / xlrd 这类重依赖。

`openpyxl` 是**可选依赖**（extra ``xlsx``）：只有真的解析名录附件时才延迟导入。
桌面安装包默认不带它，缺了就抛 ``SourceUnavailable`` 并且提示怎么装——比让
整个 sidecar 多背 2MB 更划算（见 ``docs/PACKAGING.md``）。

表头在第 3 行（`序号 / 机构名称 / 统一社会信用代码 / 机构许可证号`），第 1、2 行是标题与
「（截至YYYY年MM月DD日）」。不写死行号：靠「这一行里有『机构名称』」定位表头，靠
「截至…」正则捞快照日，总局来年加一列或标题换行也不会整批失效。
"""

from __future__ import annotations

import io
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlencode

from qualiquery.adapters._pacing import Pacer
from qualiquery.adapters.base import (
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind, name_hash, normalize_name
from qualiquery.net.transport import ParseError, SourceUnavailable

log = logging.getLogger("qualiquery.adapters.nrta_radio_tv")

#: 缺 openpyxl 时的用户可见提示。写成可直接照抄的命令，别只说"缺少依赖"。
OPENPYXL_HINT = "未安装 openpyxl，无法解析名录附件：pip install openpyxl"

SITE = "https://weihu.nrta.gov.cn"
COLUMN_ID = "35"  # 「节目制作机构」栏目
TPL_SET_ID = "kUG4nE27cuIkcmTGVHUdh"  # 该栏目 build 模板 id（页面里写死的）
BUILD_URL = f"{SITE}/api-gateway/jpaas-publish-server/front/page/build/unit"
COLUMN_REFERER = f"{SITE}/col/col{COLUMN_ID}/index.html"

HEADERS = {"Referer": COLUMN_REFERER, "Accept": "application/json, text/plain, */*"}
ARTICLE_HEADERS = {**HEADERS, "Accept": "text/html,application/xhtml+xml"}
FILE_HEADERS = {"Referer": f"{SITE}/", "Accept": "*/*"}

#: 名录类通告的标题特征。这里**不收「持证」**：栏目里《…持证机构2017年度业绩审核
#: 工作有关事宜的通知》《…换证工作的通知》正文都没有名录表，只收「持证」会把它们
#: 全捞进来。实测该栏目 11 条通告里真正的名录类就是「名录」与「机构情况的通告」两种。
ROSTER_HINTS = ("名录", "名单", "机构情况")
#: 附件只认 xlsx（见模块注释：.xls 读不了，直接跳过）
ROSTER_SUFFIX = ".xlsx"
#: 一次刷新最多跟进几期通告。默认 2：刚过年度换版时新旧两期都要吃得到。
MAX_ARTICLES = 2
#: 频控下限：1 req/s（sources-recon §C6）
MIN_INTERVAL = 1.0

_ARTICLE_RE = re.compile(
    r'<a href="(?P<href>/art/[^"]+)"[^>]*title="(?P<title>[^"]*)"[^>]*>'
    r".*?<span>(?P<date>[\d-]{10})</span>",
    re.S,
)
_ATTACH_RE = re.compile(
    r'href="(?P<href>[^"]+?\.(?P<ext>XLSX|XLS|DOCX|DOC|PDF|ZIP))"', re.I
)
_PUBDATE_RE = re.compile(r'<meta name="PubDate" content="([^"]+)"')
_TITLE_RE = re.compile(r'<meta name="ArticleTitle" content="([^"]+)"')
_AS_OF_RE = re.compile(r"截至\s*(\d{4})\s*年\s*(\d{1,2})\s*月(?:\s*(\d{1,2})\s*日)?")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

#: 表头列名 → 内部字段。名录每年列的写法会飘，见过的都列上。
COLUMN_ALIASES: dict[str, str] = {
    "序号": "seq",
    "机构名称": "name",
    "单位名称": "name",
    "企业名称": "name",
    "统一社会信用代码": "uscc",
    "信用代码": "uscc",
    "机构许可证号": "license_no",
    "许可证号": "license_no",
    "经营许可证号": "license_no",
    "许可证编号": "license_no",
}


def build_url(*, page: int = 1, size: int = 100, column_id: str = COLUMN_ID) -> str:
    """列表现拼接口的完整 URL（参数照抄页面里那个 ``<script … queryData=…>``）。"""
    query = {
        "parseType": "bulidstatic",
        "webId": "1",
        "tplSetId": TPL_SET_ID,
        "pageType": "column",
        "tagId": "当前栏目_内容",
        "editType": "null",
        "pageId": column_id,
        "paramJson": json.dumps({"pageNo": page, "pageSize": size}, separators=(",", ":")),
    }
    return f"{BUILD_URL}?{urlencode(query)}"


def download_urls(href: str) -> str:
    """附件链接可能是相对路径、绝对路径或裸 ``/cms_files/…``，统一补成绝对 URL。"""
    if href.startswith(("http://", "https://")):
        return href
    return SITE + (href if href.startswith("/") else "/" + href)


def parse_article_list(html: str) -> list[dict[str, str]]:
    """从 build 接口返回的 html 片段里取通告：路径 / 标题 / 日期。"""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in _ARTICLE_RE.finditer(html):
        href = match.group("href").strip()
        if href in seen:
            continue
        seen.add(href)
        out.append(
            {
                "path": href,
                "title": _clean(match.group("title")),
                "date": match.group("date"),
            }
        )
    return out


def is_roster_article(title: str) -> bool:
    """名录类通告：标题里得同时有「广播电视节目制作」和名录线索。"""
    text = title or ""
    return "广播电视节目制作" in text and any(hint in text for hint in ROSTER_HINTS)


def parse_article(html: str) -> dict[str, Any]:
    """解析通告页：标题、发布日、附件清单。"""
    title = _TITLE_RE.search(html)
    published = _PUBDATE_RE.search(html)
    attachments: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in _ATTACH_RE.finditer(html):
        href = match.group("href").strip()
        if href in seen:
            continue
        seen.add(href)
        attachments.append(
            {"url": download_urls(href), "ext": "." + match.group("ext").lower(), "label": ""}
        )
    return {
        "title": _clean(title.group(1)) if title else "",
        "published_at": published.group(1).strip() if published else None,
        "attachments": attachments,
    }


def roster_attachments(article: dict[str, Any]) -> list[dict[str, str]]:
    """只留 xlsx 附件；别的格式记一条日志（openpyxl 不读 .xls，见模块注释）。"""
    picked: list[dict[str, str]] = []
    for item in article["attachments"]:
        if item["ext"] == ROSTER_SUFFIX:
            picked.append(item)
        else:
            log.info("跳过非 xlsx 附件（%s）：%s", item["ext"], item["url"])
    return picked


def parse_as_of(text: str | None) -> str | None:
    """「（截至2025年12月31日）」→ ``2025-12-31``。"""
    if not text:
        return None
    match = _AS_OF_RE.search(text)
    if match is None:
        return None
    year, month, day = match.group(1), int(match.group(2)), int(match.group(3) or 1)
    return f"{year}-{month:02d}-{day:02d}"


def parse_roster_xlsx(content: bytes) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """把名录 xlsx 读成 (记录列表, 元信息)。规则见模块 docstring 末段。"""
    try:
        import openpyxl
    except ImportError as exc:  # 可选依赖：默认打包不带
        raise SourceUnavailable(OPENPYXL_HINT) from exc

    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"名录 xlsx 打不开，可能不是真的 xlsx：{exc}") from exc

    try:
        sheet = workbook[workbook.sheetnames[0]]
        header: list[str] | None = None
        mapping: dict[int, str] = {}
        as_of: str | None = None
        preamble: list[str] = []
        records: list[dict[str, Any]] = []

        for raw in sheet.iter_rows(values_only=True):
            cells = ["" if cell is None else str(cell).strip() for cell in raw]
            if header is None:
                joined = " ".join(cell for cell in cells if cell)
                as_of = as_of or parse_as_of(joined)
                if "机构名称" in cells or "单位名称" in cells:
                    header = cells
                    mapping = {
                        index: COLUMN_ALIASES[name]
                        for index, name in enumerate(cells)
                        if name in COLUMN_ALIASES
                    }
                elif joined:
                    preamble.append(joined)
                continue

            row = {
                field: cells[index]
                for index, field in mapping.items()
                if index < len(cells) and cells[index]
            }
            if row.get("name"):
                records.append(row)

        if header is None:
            raise ParseError("名录 xlsx 里找不到表头行（没有『机构名称』列），版式变了")
        return records, {
            "as_of": as_of,
            "header": header,
            "preamble": preamble,
            "columns": sorted(set(mapping.values())),
        }
    finally:
        workbook.close()


def _clean(raw_html: str) -> str:
    text = _TAG_RE.sub("", raw_html or "").replace("&nbsp;", " ")
    return _WS_RE.sub(" ", text).strip()


class NrtaRadioTvAdapter(Adapter):
    id = "nrta_radio_tv"
    label = "广播电视节目制作经营许可 · 年度持证名录"
    categories = (Category.RADIO_TV_PRODUCTION,)
    channel = Channel.INDEX
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO, TargetKind.USCC)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 180
    caveats = (
        "名录口径：《在京中央单位及其直属机构持证单位名录》，实测 97 家（截至 2025-12-31）；"
        "省局发的证不在这份文件里，查不到不等于没证",
        "名单是年度快照，不含有效期与发证机关，不体现快照日之后的失效/注销",
        "一次刷新只吃最新 1~2 期 xlsx 附件；2022 那期是 .xls，openpyxl 读不了会跳过",
        "栏目列表由 CMS 的 build 接口现拼（无验证码、无登录），走一次刷新约 3~5 个请求",
    )
    version = "1"

    #: 最近一次 refresh 的续跑点（正在处理的通告路径），供编排层中断后续跑。
    progress: str | None = None

    async def refresh(self, cursor: str | None, ctx: LookupContext) -> AsyncIterator[LicenseDraft]:
        pacer = Pacer(float(ctx.params.get("min_interval", MIN_INTERVAL)))
        max_articles = int(ctx.params.get("max_articles") or MAX_ARTICLES)
        raw_budget = ctx.params.get("max_records")
        budget = int(raw_budget) if raw_budget is not None else None

        articles = await self._list_roster_articles(ctx, pacer, ctx.params.get("column_id"))
        if not articles:
            ctx.log("节目制作机构栏目里没有名录类通告——可能版面调整了")
            return

        start = 0
        if cursor:
            paths = [item["path"] for item in articles]
            if cursor in paths:
                start = paths.index(cursor) + 1
            else:
                # 站点换版/通告被删时续跑点找不到：从头发车（索引层按证号去重，重跑安全）
                log.warning("续跑点 %r 不在当前通告列表里，从头刷新", cursor)

        emitted = 0
        for article in articles[start : start + max_articles]:
            self.progress = article["path"]
            async for draft in self._drain_article(ctx, article, pacer):
                yield draft
                emitted += 1
                if budget is not None and emitted >= budget:
                    ctx.log("达到本次条数上限 %s，续跑点 %s", budget, self.progress)
                    return
            self.progress = None

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        """索引型源不联网：查询由 ``core/indexer.lookup_index`` 负责。"""
        raise SourceUnavailable("该源为索引型，请先刷新索引（qualiquery index --source nrta_radio_tv）")

    # ---- 内部 ----
    async def _list_roster_articles(
        self, ctx: LookupContext, pacer: Pacer, column_id: Any
    ) -> list[dict[str, str]]:
        await pacer.wait()
        resp = await ctx.transport.get(build_url(column_id=str(column_id or COLUMN_ID)), headers=HEADERS)
        try:
            body = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise ParseError(f"栏目接口返回的不是 JSON：{exc}") from exc
        if not isinstance(body, dict) or str(body.get("code")) != "200":
            raise SourceUnavailable(
                f"栏目接口返回 code={body.get('code') if isinstance(body, dict) else body}"
                f" message={body.get('message') if isinstance(body, dict) else ''}"
            )
        html = (body.get("data") or {}).get("html")
        if not isinstance(html, str):
            raise ParseError("栏目接口结构变更：data.html 缺失")

        everything = parse_article_list(html)
        articles = [item for item in everything if is_roster_article(item["title"])]
        # 新的在前：日期倒序，同日期保留页面顺序
        articles.sort(key=lambda item: item["date"], reverse=True)
        ctx.log("栏目共 %s 条通告，其中名录类 %s 条", len(everything), len(articles))
        return articles

    async def _drain_article(
        self, ctx: LookupContext, article: dict[str, str], pacer: Pacer
    ) -> AsyncIterator[LicenseDraft]:
        url = SITE + article["path"]
        await pacer.wait()
        resp = await ctx.transport.get(url, headers=ARTICLE_HEADERS)
        meta = parse_article(resp.text)
        attachments = roster_attachments(meta)
        title = meta["title"] or article["title"]
        if not attachments:
            ctx.log("通告《%s》没有 xlsx 附件，跳过", title)
            return

        for attachment in attachments:
            await pacer.wait()
            file_resp = await ctx.transport.get(
                attachment["url"], headers={**FILE_HEADERS, "Referer": url}
            )
            if not file_resp.content:
                raise SourceUnavailable(f"名录附件下载为空：{attachment['url']}")
            records, info = parse_roster_xlsx(file_resp.content)
            batch = f"nrta:{info['as_of'] or article['date']}"
            ctx.log("名录《%s》：%s 条（截至 %s）", title, len(records), info["as_of"])
            for row in records:
                yield self._to_draft(
                    row,
                    batch=batch,
                    article=title,
                    as_of=info["as_of"],
                    published_at=meta["published_at"] or article["date"],
                    source_url=url,
                )

    @staticmethod
    def _to_draft(
        row: dict[str, Any],
        *,
        batch: str,
        article: str,
        as_of: str | None,
        published_at: str | None,
        source_url: str,
    ) -> LicenseDraft:
        name = str(row.get("name") or "").strip()
        return LicenseDraft(
            category=Category.RADIO_TV_PRODUCTION,
            license_no_raw=str(row.get("license_no") or "").strip(),
            scope=name or None,
            # 名单口径：名录里有的就是「截至该日持证」。更细的时效本文件不提供，
            # 所以 issued_at/expires_at/authority 一律 None，不编。
            status=LicenseStatus.VALID,
            issued_at=None,
            expires_at=None,
            authority=None,
            confidence=0.9 if row.get("license_no") else 0.6,
            payload={
                "batch": batch,
                "article": article,
                "as_of": as_of,
                "published_at": published_at,
                "source_url": source_url,
                "name": name,
                "uscc": row.get("uscc") or None,
                "seq": row.get("seq") or None,
                "roster": row,
            },
        )


def index_key(draft: LicenseDraft) -> tuple[str, str]:
    """索引去重键：(归一化机构名, 归一化证号)，与 ``vatsc_batch`` 同口径。

    名录里没有稳定的主体 id；统一社会信用代码能当更好的主体键，但这一列实测会缺，
    所以没有拿它当主键（缺了就会把所有无信用代码的机构并成一类）。
    """
    scope = draft.scope or ""
    return normalize_name(scope) or name_hash(scope), draft.license_no_normalized
