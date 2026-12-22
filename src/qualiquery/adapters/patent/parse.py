"""专利公布公告结果页的解析（纯函数，便于离线测试）。

页面形态（2026-12-21 实测，见 docs/research/ip-sources.md）：

    <div id="result">
      <div class="overview-default">
        <div class="item">
          <h1 class="title">[发明公布] 游戏对局匹配方法、装置、计算机设备及存储介质</h1>
          <dl><dt>申请公布号：</dt><dd>CN123305435A</dd></dl>
          <dl><dt>申请公布日：</dt><dd>2026.12.18</dd></dl>
          <dl><dt>申请号：</dt><dd>2025108035079</dd></dl>
          <dl><dt>申请日：</dt><dd>2025.06.16</dd></dl>
          <dl><dt>申请人：</dt><dd>腾讯科技（深圳）有限公司</dd></dl>
          <dl><dt>发明人：</dt><dd>陈冠宇</dd></dl>
          ...
          <dl><dt>分类号：</dt><dd>A63F13/795(2014.01)I;</dd></dl>

几点必须记住：

1. 正文是 **HTML 数字实体**（``&#x4E13;``），必须先 ``html.unescape`` 再匹配，
   否则中文键一个都认不出来；
2. ``<dt>/<dd>`` 里带大量换行与行内空白，匹配完要压掉；
3. 申请人可能有多个，用 ``;`` / ``；`` 分隔（例：``华为技术有限公司;斯图加特大学``）；
4. 「分类号」块里还有一层 ``<div class="allinfo">``，里面也散着 ``<dt>/<dd>``（专利代理机构、
   专利代理师）。行内正则因此限定 ``<dl>`` 紧跟 ``<dt>``，不会把这些抓进来；
5. 结果为空时页面是另一套文案（``抱歉，没有您要查询的结果！``），没有 ``共 N 页``。
"""

from __future__ import annotations

import html as html_mod
import re
from dataclasses import dataclass, field

#: 一条结果行的分隔标记
ROW_MARK = '<div class="item">'

#: ``[发明公布] 标题``
_TITLE_RE = re.compile(r'<h1 class="title">\s*\[([^\]]{1,20})\]\s*([^<]*)</h1>', re.S)
#: ``<dl><dt>键：</dt><dd>值`` —— 故意**不要求** ``</dd>``：
#: 「分类号」那个 dd 里还挂着 ``<a>全部</a>`` 与嵌套的 ``<div class="allinfo">``，
#: 写成 ``([^<]*)</dd>`` 会一个都匹配不上（实测踩过）。取到第一个 ``<`` 为止正好是主值。
_DL_RE = re.compile(r"<dl[^>]*>\s*<dt>\s*([^<]{1,30}?)\s*</dt>\s*<dd>\s*([^<]*)", re.S)
#: 分页：``共 19738 页``
_TOTAL_PAGES_RE = re.compile(r"共\s*(\d+)\s*页")
#: 每页条数（隐藏域 ``<input id="pageSize" ... value="3">``）
_PAGE_SIZE_RE = re.compile(r'id="pageSize"[^>]*value="(\d+)"')

#: 源站"查无结果"的文案（实测两种都出现过）
EMPTY_MARKERS = ("没有您要查询的结果", "无查询结果", "没有找到相关")

#: 结果行里的字段别名 —— 发明专利与外观设计的键名不一样，统一到这里
_ALIASES: dict[str, tuple[str, ...]] = {
    "pub_no": ("申请公布号", "授权公告号", "公布号", "公告号", "注册号"),
    "pub_date": ("申请公布日", "授权公告日", "公布日", "公告日"),
    "app_no": ("申请号",),
    "app_date": ("申请日",),
    "applicant": ("申请人", "申请（专利权）人", "申请(专利权)人", "专利权人", "注册人"),
    "inventor": ("发明人", "设计人"),
    "address": ("地址",),
    "ipc": ("分类号", "洛迦诺分类号"),
}

#: 申请人分隔符（实测 ``;``，全角也有）
_APPLICANT_SEP_RE = re.compile(r"[;；,，、]\s*")


@dataclass(frozen=True, slots=True)
class PatentHit:
    """结果页里的一条专利文献。"""

    kind: str            # 发明公布 / 发明授权 / 实用新型 / 外观设计 / 空串
    name: str            # 专利名称
    pub_no: str          # 申请公布号 / 授权公告号
    pub_date: str        # 公布日 / 公告日
    app_no: str          # 申请号
    app_date: str        # 申请日
    applicants: tuple[str, ...] = ()
    inventor: str = ""
    address: str = ""
    ipc: str = ""
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        """去重键：公布号优先，退化到申请号。"""
        return self.pub_no or self.app_no


@dataclass(frozen=True, slots=True)
class ResultPage:
    hits: tuple[PatentHit, ...]
    total_pages: int | None
    page_size: int
    empty: bool

    @property
    def keyword_hit_estimate(self) -> int | None:
        """按 ``共 N 页 × 每页条数`` 估的**关键词命中**条数。

        这不是"该主体的专利数"：源站把同一个词同时丢进申请人/发明人/名称/摘要做 OR 匹配，
        命中里混着别人的、也混着只在摘要里出现的。只作量级参考，站点超过 10000 条还会不排序。
        """
        if self.total_pages is None or not self.page_size:
            return None
        return self.total_pages * self.page_size


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def split_applicants(raw: str) -> tuple[str, ...]:
    parts = [p for p in _APPLICANT_SEP_RE.split(_squeeze(raw)) if p]
    return tuple(parts)


def _row_from_block(block: str) -> PatentHit | None:
    pairs: dict[str, str] = {}
    for m in _DL_RE.finditer(block):
        key = _squeeze(m.group(1)).rstrip("：:")
        pairs.setdefault(key, _squeeze(m.group(2)))

    def pick(field_name: str) -> str:
        for alias in _ALIASES[field_name]:
            if pairs.get(alias):
                return pairs[alias]
        return ""

    title = _TITLE_RE.search(block)
    kind = _squeeze(title.group(1)) if title else ""
    name = _squeeze(title.group(2)) if title else ""

    hit = PatentHit(
        kind=kind,
        name=name,
        pub_no=pick("pub_no"),
        pub_date=pick("pub_date"),
        app_no=pick("app_no"),
        app_date=pick("app_date"),
        applicants=split_applicants(pick("applicant")),
        inventor=pick("inventor"),
        address=pick("address"),
        ipc=pick("ipc"),
    )
    # 没有编号也没有名称的行不是结果行（例如搜索表单里的 .item）
    if not (hit.pub_no or hit.app_no or hit.name):
        return None
    return hit


def parse_result_page(page_html: str) -> ResultPage:
    """把结果页 HTML 解析成 ``ResultPage``。

    空结果页不是错误：``empty=True`` + ``hits=()``，调用方据此产出**负证据**。
    """
    if not page_html or not page_html.strip():
        return ResultPage(hits=(), total_pages=None, page_size=0, empty=False)

    text = html_mod.unescape(page_html)

    total_m = _TOTAL_PAGES_RE.search(text)
    total_pages = int(total_m.group(1)) if total_m else None
    size_m = _PAGE_SIZE_RE.search(text)
    page_size = int(size_m.group(1)) if size_m else 0

    blocks = text.split(ROW_MARK)[1:]
    hits: list[PatentHit] = []
    seen: set[str] = set()
    for block in blocks:
        hit = _row_from_block(block)
        if hit is None:
            continue
        key = hit.key or hit.name
        if key in seen:
            continue
        seen.add(key)
        hits.append(hit)

    empty = not hits and any(marker in text for marker in EMPTY_MARKERS)
    return ResultPage(
        hits=tuple(hits),
        total_pages=total_pages,
        page_size=page_size,
        empty=empty,
    )


def applicant_matches(hit: PatentHit, wanted_normalized: str) -> bool:
    """申请人里是否有**精确**等于查询名称的那一个。

    只做归一化等值（全角括号转半角、去空白，见 ``core.normalize.normalize_name``），
    不做包含/相似度判断 —— ``腾讯科技（深圳）有限公司`` 与 ``广州腾讯科技有限公司``
    是两家主体，模糊匹配会把结论嫁接到错的公司上。
    """
    if not wanted_normalized:
        return False
    return any(_norm(name) == wanted_normalized for name in hit.applicants)


def _norm(name: str) -> str:
    from qualiquery.core.normalize import normalize_name

    return normalize_name(name)
