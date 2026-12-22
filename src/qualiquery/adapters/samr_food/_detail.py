"""甘肃食品生产许可 · **详情页**解析（``Detail.aspx?CertId=…``）。

### 详情页怎么进（实测，2026-12-20）

列表页每行的「查看」不是一条链接，而是 ASP.NET 回发::

    <a id="rptList_ctl00_lbtnView"
       href="javascript:__doPostBack('rptList$ctl00$lbtnView','')">查看</a>

也就是说**列表页 HTML 里没有详情 URL，也没有 CertId**（``grep CertId`` 为 0）。
真正的入口是：拿**搜索结果页**的 ``__VIEWSTATE`` 原样回发一次，服务端 **302** 到::

    Location: http://36.142.16.101:8093/Cert/FoodProduction/Detail.aspx?CertId=1312

回发体只需要 ``__VIEWSTATE`` / ``__VIEWSTATEGENERATOR`` / ``tm_id`` / ``node_id``
+ 三个检索框的原值 + ``__EVENTTARGET=rptList$ctlNN$lbtnView``。

**坑（踩了两次才通）**：回发体里**不能带 ``Button1``**。带上（哪怕值是空串）服务端
就当成"又按了一次查询"，直接重渲染列表页并返回 200——看起来"请求成功了"，
其实一直没进详情。浏览器不会带它，因为 ``__doPostBack`` 用的是 ``form.submit()``，
而 submit 按钮不属于提交内容。

另一个好处：同一份 ``__VIEWSTATE`` 可以**重复回发**（``ctl00``、``ctl01``…各自出各自的
详情，实测无 one-time 校验），所以一次查询里补 N 条详情只需要一份状态。

### 详情页结构

服务端渲染的死 HTML，没有 JS 参与，字段名写在 ``<span id="lblXxx">`` 里：
``lblOrgName / lblUSCC / lblLegalPerson / lblAddress / lblOperationAddress /
lblCategory / lblCertNo / lblIssueOrg / lblPubDate / lblVaildDate``（``Vaild`` 是站点的
拼写错误，别"修正"它，改了就取不到值）。产品明细是**嵌套的第二张表**，四列：
``食品、食品添加剂类别 / 类别编号 / 类别名称 / 品种明细``。

解析顺序：先认 span id（最稳），认不到再按左侧标签格 ``class="bua-jc"`` 兜底——
站点改 id 时不必改代码。
"""

from __future__ import annotations

import html as html_mod
import re
from typing import Any
from urllib.parse import urljoin

from qualiquery.net.transport import ParseError

#: ``<span id="…">`` → 字段名
SPAN_KEYS: dict[str, str] = {
    "lblOrgName": "producer",
    "lblUSCC": "uscc",
    "lblLegalPerson": "legal_representative",
    "lblAddress": "domicile",
    "lblOperationAddress": "production_address",
    "lblCategory": "food_category",
    "lblCertNo": "license_no",
    "lblIssueOrg": "authority",
    "lblPubDate": "issued_at",
    "lblVaildDate": "expires_at",  # 站点原文就是 Vaild
}

#: 左侧标签文案 → 字段名（去括号后比对；id 改版的兜底）
LABEL_KEYS: dict[str, str] = {
    "生产者名称": "producer",
    "统一社会信用代码": "uscc",
    "法定代表人": "legal_representative",
    "住所": "domicile",
    "生产地址": "production_address",
    "食品分类": "food_category",
    "许可证编号": "license_no",
    "发证机关": "authority",
    "发证日期": "issued_at",
    "有效期至": "expires_at",
}

#: 产品明细表头（四列，顺序按表头实际顺序映射）
PRODUCT_COLUMNS: dict[str, str] = {
    "食品、食品添加剂类别": "category",
    "类别编号": "code",
    "类别名称": "name",
    "品种明细": "detail",
}
PRODUCT_KEYS = ("category", "code", "name", "detail")

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
_SPAN_TMPL = r'id="{}"[^>]*>(.*?)</span>'
_LABEL_CELL_RE = re.compile(
    r'class="bua-jc"[^>]*>([^<>]{1,20})</td>\s*<td[^>]*>(.*?)</td>', re.S | re.I
)
_CELL_RE = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_POSTBACK_RE = re.compile(r"__doPostBack\(\s*'([^']*)'", re.I)


def text(raw_html: str) -> str:
    """去标签 + 折叠空白；``&nbsp;`` 当空格。"""
    stripped = _TAG_RE.sub("", raw_html)
    return _SPACE_RE.sub(" ", stripped.replace("&nbsp;", " ").replace("\ufeff", "")).strip()


def _cells(row_html: str) -> list[str]:
    return [text(cell) for cell in _CELL_RE.findall(row_html)]


def _label_key(label: str) -> str | None:
    """``法定代表人（负责人）`` → ``法定代表人`` → ``legal_representative``。"""
    return LABEL_KEYS.get(_PAREN_RE.sub("", label).strip() or label.strip())


def parse_products(html: str) -> list[dict[str, str]]:
    """产品明细（嵌套表）。找不到就返回空列表——不少记录本来就只有一行/无明细。

    表头按名字映射列（站点理论上可以调换列序），认不全就按固定四列位置取。
    """
    marker = html.find("产品明细")
    if marker < 0:
        return []
    start = html.find("<table", marker)
    if start < 0:
        return []
    end = html.find("</table>", start)
    segment = html[start : end if end > start else None]
    rows = _ROW_RE.findall(segment)
    if not rows:
        return []

    header = _cells(rows[0])
    columns: list[str | None] = [PRODUCT_COLUMNS.get(cell) for cell in header]
    if not all(key in columns for key in PRODUCT_KEYS):
        columns = list(PRODUCT_KEYS)[: max(len(header), 4)]

    out: list[dict[str, str]] = []
    for row_html in rows[1:]:
        cells = _cells(row_html)
        if not cells or not any(cells):
            continue
        item = {key: "" for key in PRODUCT_KEYS}
        for index, value in enumerate(cells):
            key = columns[index] if index < len(columns) else None
            if key:
                item[key] = value
        out.append(item)
    return out


def parse_detail(html: str) -> dict[str, Any]:
    """解析详情页为语义化字段 dict。

    只放进**源站确实写了值**的字段；空值（例如某些记录「发证机关」为空）直接不出现在
    返回值里，上层据此把 ``authority`` 留 ``None``（见 ``adapters/base.py`` 铁律 2）。
    一条都认不出来就抛 ``ParseError``——那说明回发拿到的不是详情页（站点改版）。
    """
    fields: dict[str, Any] = {}
    # 1) span id
    for span_id, key in SPAN_KEYS.items():
        match = re.search(_SPAN_TMPL.format(span_id), html, re.S | re.I)
        if match:
            value = text(match.group(1))
            if value:
                fields.setdefault(key, value)
    # 2) 标签格兜底（id 改名的情形）
    for match in _LABEL_CELL_RE.finditer(html):
        key = _label_key(text(match.group(1)))
        if key and key not in fields:
            value = text(match.group(2))
            if value:
                fields[key] = value

    products = parse_products(html)
    if not fields and not products:
        raise ParseError(
            "甘肃食品生产详情页里没有任何可识别字段（可能改版，或回发拿到的不是详情页）"
        )
    fields["products"] = products
    return fields


def detail_entry(row_html: str, *, base_url: str) -> dict[str, str | None]:
    """一条列表数据行的详情入口。

    返回 ``{"postback": "rptList$ctl00$lbtnView", "url": None}``；站点哪天换成直链
    （``href="Detail.aspx?CertId=…"``）则 ``postback`` 为 ``None``、``url`` 有值。
    两个都认不出就是两个 ``None``——**不按行号猜 ``ctlNN``**：错一行就把别家的证
    挂到用户头上（``adapters/base.py`` 铁律 2）。
    """
    raw = html_mod.unescape(row_html)
    match = _POSTBACK_RE.search(raw)
    postback = match.group(1) if match and match.group(1) else None
    url: str | None = None
    for href in re.findall(r'href="([^"]+)"', raw, re.I):
        if "Detail.aspx" in href:
            url = urljoin(base_url, href)
            break
    if postback is None and url is None:
        return {"postback": None, "url": None}
    return {"postback": postback, "url": url}
