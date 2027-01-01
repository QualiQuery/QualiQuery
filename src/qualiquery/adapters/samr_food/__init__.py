"""食品生产 / 经营许可渠道（市场监管总局体系的公开查询入口）。

### 为什么不是"一个国家级接口"

国家级入口 `https://spaqjg.e-cqs.cn/spscxk/` 只是一个**跳转壳**：`js/index.js` 里硬编码了
31 个省级查询直链（`.probe` 里存了原文），形态五花八门——域名 / 裸 IP + 非标端口、
WebForms / JSP / Vue SPA / 政务云 iframe。本次把 20 个省级入口逐个探过（见
``docs`` 与交付报告表），只有**甘肃**这一档是「纯 HTTP + 无验证码 + 服务端渲染表格」。

### 生产许可：甘肃省市场监管局行政许可审批系统（已验证取数）

::

    GET  http://36.142.16.101:8093/Cert/FoodProduction/List.aspx
    POST 同一 URL，ASP.NET WebForms：
         __VIEWSTATE / __VIEWSTATEGENERATOR / tm_id=7 / node_id=GKzjj
         txtOrgName=企业名称 | txtUSCC=统一社会信用代码 | txtCertNO=许可证编号
         Button1=查  询

实测要点（都是踩过的）：

1. **必须回传 ``__VIEWSTATE``**，且每次响应都会换一份新的；不带就是空表。
2. 三个检索框是**独立字段**，只能用一个：名称进 ``txtOrgName``、USCC 进 ``txtUSCC``、
   许可证号进 ``txtCertNO``。塞错字段不会报错，只会返回全量第一页——比报错更坑。
3. ``tm_id`` / ``node_id`` 是隐藏域，服务端按 URL 绑死数据集：把 ``tm_id`` 改成 5/6/8/9/10
   实测返回的还是同一张食品生产表，所以**别指望靠改隐藏域切到食品经营**。
4. 空条件提交 = 全量第一页（10 行/页），带条件提交 = 过滤后的结果集。
5. 表格 7 列：序号 / 生产者名称 / 生产地址 / 许可证编号 / 发证日期 / 有效期至 / 操作。

### 详情页：补 6 个列表层没有的字段

列表页只有 7 列（序号/生产者名称/生产地址/许可证编号/发证日期/有效期至/操作），
**统一社会信用代码、法定代表人、住所、食品分类、发证机关、品种明细全在详情页**
（见 ``_detail.py`` 的模块文档，那里写清了回发入口与踩过的坑）。

请求预算：一次查询 = 1 次列表页 GET + 1 次检索 POST + **每条详情 2 次请求**
（回发拿 302 + GET 详情页）。所以默认只给前 ``detail_limit=3`` 条补详情，其余
保留列表字段；详情失败**不影响**整次查询，只记 ``payload["detail_failed"]=True``。

### 经营许可：本适配器**没有**接通，不假装接通

食品经营许可的三条公开入口都被图像题挡住，且都不在本项目能力范围内：

| 入口 | 实测 |
| --- | --- |
| 总局「全国食品经营许可（社会公众查询）」``spjyxk.gsxt.gov.cn/cfdaPub/index/page/`` | 裸 HTTP 521（云盾）；浏览器可打开，但每次查询都弹**拼图滑块**（``POST /bizlic-pub-server/enManagerApi/getSlideImage``，返回 ``imageToken`` + ``backImage``），拼图验证后拿不到校验协议 |
| 山东 ``xzxk.amr.shandong.gov.cn/SYWEB`` | 表单带 4 位**字符码** ``loginCode`` |
| 国家级 ``spaqjg.e-cqs.cn/fplq_server``（山西/海南/兵团/全国 dq=） | ``GET …/captcha`` 返回 base64 图片（100×40 字符码） |

所以 ``dataset="business"`` 会抛 ``SourceUnavailable`` 并带上这段原因，
而不是返回空列表——空列表会被上层当成"该企业没有食品经营许可"，那是错的。
"""

from __future__ import annotations

import html as html_mod
import logging
import re
from typing import Any
from urllib.parse import urlsplit

from qualiquery.adapters.base import (
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.adapters.samr_food._detail import detail_entry, parse_detail
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind
from qualiquery.core.ratelimit import limiter
from qualiquery.net.transport import ParseError, SourceUnavailable

log = logging.getLogger("qualiquery.adapters.samr_food")

GANSU_BASE = "http://36.142.16.101:8093"
GANSU_LIST = f"{GANSU_BASE}/Cert/FoodProduction/List.aspx"
GANSU_HEADERS = {
    "Referer": GANSU_LIST,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# 这些站更敏感：单主机串行 + ≥1.5 s 间隔（设计口径见交付说明）
MIN_INTERVAL = (1.5, 2.0)

DATASETS: dict[str, tuple[str, str]] = {
    # dataset -> (资质类别, 人话名)
    "production": (Category.FOOD_PRODUCTION, "食品生产许可"),
    "business": (Category.FOOD_BUSINESS, "食品经营许可"),
}
DEFAULT_DATASET = "production"

# 查询框 → 目标类型。宁可显式映射，也不要把 USCC 丢进名称框（服务端不报错，只返回全量）
FIELD_BY_KIND: dict[TargetKind, str] = {
    TargetKind.ENTITY_NAME: "txtOrgName",
    TargetKind.USCC: "txtUSCC",
    TargetKind.LICENSE_NO: "txtCertNO",
}

# 页面上有三张表：检索表单、分页条、结果表。检索表单的**标签**里就有"生产者名称"
# "许可证编号"字样（`<td>生产者名称 ：</td><input …>`），只判断单个词会误命中表单表，
# 于是在这里要求三个列名同时出现（实测结果表头是 序号/生产者名称/生产地址/许可证编号/发证日期/有效期至/操作）。
_HEADER_KEYS = ("序号", "生产者名称", "有效期至")
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

# 一次查询最多给几条记录补详情。详情页每条要 2 次请求（回发 302 + 详情页 GET），
# 而列表页一页最多 10 行，所以上限就是 10。
DEFAULT_DETAIL_LIMIT = 3
MAX_DETAIL_LIMIT = 10


def pick_field(target: Any) -> tuple[str, str]:
    """(表单字段名, 检索值)。检索值一律用归一化值——原样输入常带全角/空格。"""
    field = FIELD_BY_KIND.get(target.kind, "txtOrgName")
    return field, target.normalized or target.value


def hidden_fields(html: str) -> dict[str, str]:
    """ASP.NET 的隐藏域（含 ``__VIEWSTATE``）。"""
    return {
        m.group(1): html_mod.unescape(m.group(2))
        for m in re.finditer(
            r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html, re.I
        )
    }


def _cells(row_html: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell)).strip()
        for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, re.S | re.I)
    ]


def _is_data_row(cells: list[str]) -> bool:
    """数据行：序号 / 名称 / 地址 / 许可证号 / 发证日期 / 有效期至 / 操作，且许可证号非空。"""
    return len(cells) >= 6 and bool(cells[3].strip())


def result_row_htmls(html: str) -> list[str]:
    """结果表里每个**数据行**的原始 ``<tr>`` 内文。

    与 :func:`parse_result_table` 共用同一份表头判据与行过滤条件，所以两个列表
    天然逐行对齐——详情入口按行取，对齐错了就会把别家的证挂到用户头上。
    """
    for table in re.findall(r"<table[^>]*>.*?</table>", html, re.S | re.I):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S | re.I)
        if not rows:
            continue
        header = _cells(rows[0])
        joined = " ".join(header)
        if not all(key in joined for key in _HEADER_KEYS):
            continue
        return [row for row in rows[1:] if _is_data_row(_cells(row))]
    raise ParseError("甘肃食品生产结果页里找不到带『生产者名称』表头的结果表（可能改版）")


def parse_result_table(html: str) -> list[dict[str, str]]:
    """从结果页里抠出数据行。

    返回字段：seq / producer / address / license_no / issued_at / expires_at。
    只认"表头里有『生产者名称』且行是 6 列以上"的那张表——页面上还有两张表单表格，
    按 ``<table>`` 顺序取第一张会拿到检索框。
    """
    out: list[dict[str, str]] = []
    for row_html in result_row_htmls(html):
        cells = _cells(row_html)
        out.append(
            {
                "seq": cells[0],
                "producer": cells[1],
                "address": cells[2],
                "license_no": cells[3].strip(),
                "issued_at": cells[4],
                "expires_at": cells[5],
            }
        )
    return out


def detail_limit(params: Any) -> int:
    """``params["detail_limit"]`` → 补几条详情（0 = 一条都不补）。"""
    raw = (params or {}).get("detail_limit", DEFAULT_DETAIL_LIMIT)
    if raw is None:
        return DEFAULT_DETAIL_LIMIT
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise SourceUnavailable(
            f"detail_limit 需为整数（0–{MAX_DETAIL_LIMIT}），收到 {raw!r}"
        ) from exc
    return max(0, min(value, MAX_DETAIL_LIMIT))


def postback_form(
    hidden: dict[str, str], *, target: str, search: dict[str, str]
) -> dict[str, str]:
    """详情回发体。**不能带 ``Button1``**，否则服务端按"再查一次"处理并返回列表页。"""
    form = {key: value for key, value in hidden.items() if key != "Button1"}
    form.update(search)
    form["__EVENTTARGET"] = target
    form["__EVENTARGUMENT"] = ""
    form.pop("Button1", None)
    return form


def search_fields(ctx: LookupContext) -> dict[str, str]:
    """三个检索框的提交值。只有一个是目标，其余必须显式清空（服务端不报错，只返回全量）。"""
    field, value = pick_field(ctx.target)
    body = {"txtOrgName": "", "txtUSCC": "", "txtCertNO": ""}
    body[field] = value
    return body


def status_of(expires_at: str | None, now_ts: str) -> str:
    """按有效期判断状态。

    ``now_ts`` 用 ``YYYY-MM-DD`` 传入而不是读系统时钟，便于测试固定时间；
    日期缺失就 ``unknown``——不猜成 valid。
    """
    if not expires_at or not _DATE_RE.match(expires_at.strip()):
        return LicenseStatus.UNKNOWN
    return LicenseStatus.EXPIRED if expires_at.strip() < now_ts else LicenseStatus.VALID


class SamrFoodAdapter(Adapter):
    id = "samr_food"
    label = "食品生产/经营许可"
    categories = (Category.FOOD_PRODUCTION, Category.FOOD_BUSINESS)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.USCC, TargetKind.LICENSE_NO)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 90
    caveats = (
        "只接了食品生产许可（甘肃省级入口，纯 HTTP、无验证码）；食品经营许可未接通，dataset='business' 会明确抛错而不是返回空",
        "国家级 spaqjg.e-cqs.cn 只是跳转壳：31 个省级直链里多数带字符码/政务云 iframe，换省=换实现",
        "结果是省级口径：只覆盖甘肃签发、且在甘肃省局公示库里的记录，跨省企业查不到",
        "统一社会信用代码/法定代表人/住所/食品分类/发证机关/品种明细只在详情页（列表 7 列都没有）："
        "默认只给前 3 条补（params.detail_limit 可调），每条详情多 2 次请求（回发 302 + 详情页 GET）",
        "详情页取不到时降级为列表字段并记 payload.detail_failed=true，不影响整次查询的其余记录",
    )
    version = "3"

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        return {"dataset": DEFAULT_DATASET, "detail_limit": DEFAULT_DETAIL_LIMIT}

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        dataset = str(ctx.params.get("dataset") or DEFAULT_DATASET).strip().lower()
        if dataset not in DATASETS:
            raise SourceUnavailable(
                f"未知的 dataset={dataset!r}，只支持 {sorted(DATASETS)}"
            )
        if dataset == "business":
            raise SourceUnavailable(
                "食品经营许可未接通：总局 spjyxk 拼图滑块（getSlideImage/imageToken）、"
                "山东 4 位字符码 loginCode、国家级 fplq_server 字符码——本适配器不实现这些求解"
            )

        # 参数错误在发请求之前就抛，别等白白打了几个请求才失败
        limit = detail_limit(ctx.params)
        category, label = DATASETS[dataset]
        host = urlsplit(GANSU_LIST).netloc
        limiter.configure(host, concurrency=1, min_interval=MIN_INTERVAL)

        html = await self._search_gansu(ctx)
        rows = parse_result_table(html)
        row_htmls = result_row_htmls(html)  # 与 rows 逐行对齐（同一过滤条件）
        now_ts = ctx.now.strftime("%Y-%m-%d")
        todo = min(limit, len(rows))
        ctx.log("%s（甘肃）：%s 条，补详情 %s 条", label, len(rows), todo)

        # 回发用：结果页的隐藏域（__VIEWSTATE 可重复回发，实测无 one-time 校验）
        # + 与检索时完全一致的三个检索框值
        hidden = hidden_fields(html)
        search = search_fields(ctx)

        drafts: list[LicenseDraft] = []
        fetched = failed = 0
        for index, row in enumerate(rows):
            detail: dict[str, Any] | None = None
            detail_url: str | None = None
            detail_failed = False
            if index < limit:
                entry = detail_entry(row_htmls[index], base_url=GANSU_BASE)
                try:
                    detail, detail_url = await self._fetch_detail(
                        ctx, entry, hidden=hidden, search=search, row=row
                    )
                    fetched += 1
                except Exception as exc:  # noqa: BLE001 —— 详情失败一律降级，不吃掉列表结论
                    detail_failed = True
                    failed += 1
                    ctx.log("第 %s 条详情取不到，降级为列表字段：%s", row.get("seq"), exc)
            drafts.append(
                self._to_draft(
                    row,
                    detail=detail,
                    detail_url=detail_url,
                    detail_failed=detail_failed,
                    dataset=dataset,
                    category=category,
                    now_ts=now_ts,
                )
            )
        if todo:
            ctx.log("%s（甘肃）：详情补齐 %s/%s 条，失败 %s 条", label, fetched, todo, failed)
        return drafts

    @staticmethod
    def _to_draft(
        row: dict[str, str],
        *,
        detail: dict[str, Any] | None,
        detail_url: str | None,
        detail_failed: bool,
        dataset: str,
        category: str,
        now_ts: str,
    ) -> LicenseDraft:
        """列表行 + 详情（可选）→ draft。

        字段归属按「谁的口径更硬」分：

        - **列表优先**：``producer`` / ``address`` / ``license_no`` —— 那是用户查询命中的
          那一行，详情不该改名换地址（回发错位时也有 ``_fetch_detail`` 的证号核对兜住）；
        - **详情优先**：``issued_at`` / ``expires_at`` —— 详情页是证书口径，比列表摘要准；
        - **只在详情有**：``authority`` / ``uscc`` / 法定代表人 / 住所 / 食品分类 / 品种明细。
        """
        rich = detail or {}
        issued_at = rich.get("issued_at") or (row["issued_at"] or None)
        expires_at = rich.get("expires_at") or (row["expires_at"] or None)

        payload: dict[str, Any] = {
            **row,
            "address": row["address"] or rich.get("production_address") or "",
            "dataset": dataset,
            "source": "gansu.samr",
        }
        _put(payload, "uscc", rich.get("uscc"))
        _put(payload, "legal_representative", rich.get("legal_representative"))
        _put(payload, "domicile", rich.get("domicile"))
        _put(payload, "food_category", rich.get("food_category"))
        if "products" in rich:
            products = list(rich["products"])
            payload["products"] = products
            payload["product_summary"] = [
                " / ".join(
                    part
                    for part in (
                        item.get(key, "") for key in ("category", "code", "name", "detail")
                    )
                    if part
                )
                for item in products
            ]
        _put(payload, "detail_url", detail_url)
        if detail_failed:
            payload["detail_failed"] = True

        return LicenseDraft(
            category=category,
            license_no_raw=row["license_no"],
            scope=row["producer"] or rich.get("producer") or None,
            status=status_of(expires_at, now_ts),
            status_basis="expiry" if expires_at else "hit",
            issued_at=issued_at,
            expires_at=expires_at,
            authority=rich.get("authority") or None,
            confidence=0.95 if detail else 0.92,
            payload=payload,
        )

    # ---- 甘肃省局查询 ----
    async def _search_gansu(self, ctx: LookupContext) -> str:
        page = await ctx.transport.get(GANSU_LIST, headers=GANSU_HEADERS)
        form = hidden_fields(page.text)
        if "__VIEWSTATE" not in form:
            raise ParseError("甘肃食品生产查询页缺少 __VIEWSTATE（可能改版或返回了错误页）")

        body = {
            **form,
            "tm_id": form.get("tm_id", "7"),
            "node_id": form.get("node_id", "GKzjj"),
            **search_fields(ctx),
            "Button1": "查  询",
        }
        resp = await ctx.transport.post_form(GANSU_LIST, body, headers=GANSU_HEADERS)
        if not resp.ok:
            raise SourceUnavailable(f"甘肃食品生产查询非 200（HTTP {resp.status}）")
        return resp.text

    # ---- 详情页（每条 2 次请求：回发拿 302 + 详情页 GET） ----
    async def _fetch_detail(
        self,
        ctx: LookupContext,
        entry: dict[str, str | None],
        *,
        hidden: dict[str, str],
        search: dict[str, str],
        row: dict[str, str],
    ) -> tuple[dict[str, Any], str | None]:
        url = entry.get("url")
        if url:
            resp = await ctx.transport.get(url, headers=GANSU_HEADERS)
        else:
            target = entry.get("postback")
            if not target:
                raise ParseError("列表行里没有可用的详情入口（既无回发目标也无详情直链）")
            body = postback_form(hidden, target=target, search=search)
            resp = await ctx.transport.post_form(GANSU_LIST, body, headers=GANSU_HEADERS)
        if not resp.ok:
            raise SourceUnavailable(f"甘肃食品生产详情页非 200（HTTP {resp.status}）")

        detail = parse_detail(resp.text)
        # 回发按 ctlNN 取行：万一错位，证书编号对不上就别把别家的证挂上来
        want = (row.get("license_no") or "").strip().upper()
        got = str(detail.get("license_no") or "").strip().upper()
        if want and got and want != got:
            raise ParseError(f"详情页许可证编号与列表行不一致（{got} ≠ {want}），丢弃该详情")
        return detail, getattr(resp, "url", None)


def _put(payload: dict[str, Any], key: str, value: Any) -> None:
    """只写源站确实给了值的字段，别在 payload 里堆一片 None。"""
    if value not in (None, ""):
        payload[key] = value
