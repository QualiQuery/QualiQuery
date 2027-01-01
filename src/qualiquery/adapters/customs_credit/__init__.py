"""海关企业信用 / 报关单位备案（中国海关企业进出口信用信息公示平台 · INDEX）。

平台：``https://credit.customs.gov.cn``（``Server: SingleWindow``）。实测结论（2026-12-20，
证据见 ``docs/research/sources-recon.md`` 与本节注释）：

1. **裸 HTTP 一律 412**：首访返回 2.5KB 的瑞数挑战页（``$_ts.cd`` + ``r='m'`` + 外链
   ``/ccppwebserver/<随机>/<随机>.js``），``Set-Cookie`` 下发一个随机名 cookie。
2. **Cookie 桥不够用**：把浏览器算出的 cookie 注回 ``Transport`` 之后，
   ``GET /ccppserver/ccpp/queryList`` 拿到的仍是 412，``POST`` 则拿到应用层
   「访问受限 / 应用安全防护系统」页（HTTP 400）。原因是瑞数给**每个 XHR 现算**一个
   随机名查询参数（本次会话里叫 ``cw2qEsfh``），服务端按它校验；把浏览器捕获到的
   那个值原样回放也不通过（一次性/短时效）。→ **纯 HTTP 复现不可行**。
3. **可行链路是「页面会话里发请求」**：在真浏览器页面上下文里用页面自带的 jQuery
   发 ``$.ajax``，瑞数会自己补上动态参数；响应体是 AES 密文，页面自己的
   ``window.loadAESDecryptStr``（来自 ``static/js/Mu64.js`` + ``SwCaHu_p.js``）能解成
   明文 JSON。本适配器就走这条路（:func:`_open_client`）。

四条公开名录接口（全部免登录、免验证码；实测端点与字段）::

    POST /ccppserver/ccpp/queryList                 {"manaType":"0",  "curPage","pageSize"}   高级认证企业名录
    POST /ccppserver/ccpp/queryList                 {"manaType":"C",  ...}                    失信企业名录
    POST /ccppserver/ccpp/queryBrokenPromisesRecord  {"manaType":"C",  ...}                    严重失信主体名单
    POST /ccppserver/ccpp/queryList                 {"manaType":"DEC","tradeType":"ALL", ...} 报关企业名录

响应骨架::

    {"ok":true,"data":{"curPage":"1","totalPages":N,"pageSize":"20","totalCount":M,
                       "copInfoList":[…]} | {…,"brokenPromisesRecordVos":[…]}}

两个实测坑（不要凭直觉改）：

* ``pageSize`` 服务端**硬压 20**：传 100 会静默返回 20 条、``pageSize:"20"``。
* ``totalPages`` 在 ``queryList`` 里**其实是总条数**（与 ``totalCount`` 相等：
  高级认证 7488 条 = 页面上「共 375 页」×20）；``queryBrokenPromisesRecord`` 的
  ``totalPages`` 才是页数（9 页 / 178 条）。所以页数一律用 ``totalCount`` 算。

信用等级码值（用页面自身渲染结果对齐过，见 ``.probe`` 里的对照样本）：
``0`` 高级认证企业 / ``1`` 认证企业 / ``B`` 常规企业 / ``C`` 失信企业；
严重失信主体名单没有码值，整张名单即「严重失信企业」。

**为什么不走 LOOKUP**：单一企业查询是 ``POST /ccppserver/ccpp/queryList``
``{"nameSaic":"企业名","checkCode":"4 位图形码"}``，图形码来自
``GET /ccppserver/verifyCode/creator``（100×35，4 位，带噪点干扰线）。实测提交后
（含人工识别正确码的尝试）返回的是应用层 400「访问受限 … 建议等待 1-3 小时后再试」，
即**这道门后面还有行为风控**；硬做只能做成 ``MANUAL_ONCE`` 且一次输错就吃 1–3 小时封禁。
按「拿不到就说拿不到」的原则，本适配器只做 INDEX，实时查询如实标注为未落地。
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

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
from qualiquery.net.transport import ParseError, SourceBlocked, SourceUnavailable

log = logging.getLogger("qualiquery.adapters.customs_credit")

BASE = "https://credit.customs.gov.cn"
#: 名录页（页面自带 jQuery + 解密脚本；进它比进首页更直接）
LIST_PAGE = f"{BASE}/ccppwebserver/pages/ccpp/html/declCompany.html"
QUERY_LIST = "/ccppserver/ccpp/queryList"
QUERY_SERIOUS = "/ccppserver/ccpp/queryBrokenPromisesRecord"

#: 服务端硬上限（传更大值会被静默压到 20）
PAGE_SIZE = 20
#: 频控：≥1.5s/req（本适配器默认值，可由 ``ctx.params["min_interval"]`` 覆盖）
MIN_INTERVAL = 1.5

#: 信用等级码值 → 展示文字。码值来自接口，文字用页面自身渲染结果逐一核对过。
CREDIT_LEVELS: dict[str, str] = {
    "0": "高级认证企业",
    "1": "认证企业",
    "B": "常规企业",
    "C": "失信企业",
}
#: 严重失信主体名单没有等级码值：整张名单就是该等级。
SERIOUS_LEVEL = "严重失信企业"

#: 有独立名录的三级。``认证``/``常规`` 没有名录，只能从报关企业名录的信用等级列补录。
LISTED_CREDIT_CODES = frozenset({"0", "C"})
SUPPLEMENT_CREDIT_CODES = frozenset({"1", "B"})


@dataclass(frozen=True, slots=True)
class ListSpec:
    """一条名录 = 一个接口 + 一组固定参数。"""

    tag: str
    label: str
    category: str
    path: str
    body: dict[str, Any]
    rows_key: str
    credit_code: str | None = None

    @property
    def is_credit_list(self) -> bool:
        return self.category == Category.CUSTOMS_CREDIT


LISTS: tuple[ListSpec, ...] = (
    ListSpec(
        tag="credit_high",
        label="高级认证企业名录",
        category=Category.CUSTOMS_CREDIT,
        path=QUERY_LIST,
        body={"manaType": "0", "apanage": "", "depCodeChg": ""},
        rows_key="copInfoList",
        credit_code="0",
    ),
    ListSpec(
        tag="credit_lost",
        label="失信企业名录",
        category=Category.CUSTOMS_CREDIT,
        path=QUERY_LIST,
        body={"manaType": "C", "apanage": "", "depCodeChg": ""},
        rows_key="copInfoList",
        credit_code="C",
    ),
    ListSpec(
        tag="credit_serious",
        label="严重失信主体名单",
        category=Category.CUSTOMS_CREDIT,
        path=QUERY_SERIOUS,
        body={"manaType": "C", "apanage": "", "depCodeChg": ""},
        rows_key="brokenPromisesRecordVos",
    ),
    # 报关企业名录放最后：数据量最大（实测 115,915 条 = 5,796 页），
    # 前三张信用名录先落地，中途被打断也有产出。
    ListSpec(
        tag="declaration",
        label="报关企业名录",
        category=Category.CUSTOMS_DECLARATION,
        path=QUERY_LIST,
        body={"manaType": "DEC", "tradeType": "ALL", "apanage": "", "depCodeChg": ""},
        rows_key="copInfoList",
    ),
)

SPEC_BY_TAG: dict[str, ListSpec] = {spec.tag: spec for spec in LISTS}


def _specs(selection: Any) -> tuple[ListSpec, ...]:
    """按 ``ctx.params["lists"]``（逗号分隔或可迭代）挑名录；不传=全部。"""
    if not selection:
        return LISTS
    if isinstance(selection, str):
        wanted = {part.strip() for part in selection.split(",") if part.strip()}
    else:
        wanted = {str(part).strip() for part in selection}
    picked = tuple(spec for spec in LISTS if spec.tag in wanted)
    if not picked:
        raise ValueError(f"未识别的名录集合：{sorted(wanted)}；可选 {[s.tag for s in LISTS]}")
    return picked


# ---------------------------------------------------------------- 页面会话
_AJAX_JS = """
async (args) => {
  let raw;
  try {
    raw = await new Promise((resolve) => {
      window.jQuery.ajax({
        url: args.path,
        type: 'POST',
        contentType: 'application/json;charset=UTF-8',
        dataType: 'text',
        data: JSON.stringify(args.body),
        success: (d) => resolve({ok: true, raw: d}),
        error: (x) => resolve({ok: false, status: x && x.status,
                               text: String((x && x.responseText) || '').slice(0, 300)}),
      });
    });
  } catch (e) {
    return {ok: false, thrown: String(e)};
  }
  if (!raw.ok) return raw;
  try {
    return {ok: true, plain: window.loadAESDecryptStr(raw.raw)};
  } catch (e) {
    return {ok: false, decrypt_error: String(e)};
  }
}
"""


class QueryClient(Protocol):
    """页面会话里发一条 POST 并拿回解密后的 JSON。"""

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]: ...


class _PageClient:
    def __init__(self, session: Any) -> None:
        self._session = session

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            res = await self._session.page.evaluate(_AJAX_JS, {"path": path, "body": body})
        except Exception as exc:  # noqa: BLE001
            raise SourceBlocked(f"页面内请求失败：{exc}", detail=str(exc)[:200]) from exc
        if not isinstance(res, dict):
            raise ParseError("页面脚本返回结构不认识（不是对象）")
        if res.get("decrypt_error"):
            raise ParseError(f"响应解密失败：{res['decrypt_error']}")
        if res.get("ok") is not True:
            status = res.get("status")
            text = str(res.get("text") or res.get("thrown") or "")
            if "访问受限" in text or "安全防护" in text:
                raise SourceBlocked("海关应用安全防护拦截（400 访问受限）", detail=text[:200])
            raise SourceBlocked(f"页面内请求被拒（{status}）", detail=text[:200])
        plain = res.get("plain")
        try:
            data = json.loads(plain)
        except Exception as exc:  # noqa: BLE001
            raise ParseError("解密后不是合法 JSON", detail=str(plain)[:200]) from exc
        if not isinstance(data, dict):
            raise ParseError("解密后不是 JSON 对象")
        return data


@asynccontextmanager
async def _open_client(url: str = LIST_PAGE) -> AsyncIterator[QueryClient]:
    """开一个已过瑞数挑战的页面会话。测试里替换它即可离线跑。"""
    from qualiquery.net import browser as browser_mod

    try:
        async with browser_mod.page_session(url) as session:
            yield _PageClient(session)
    except browser_mod.BrowserUnavailable as exc:
        raise SourceBlocked(
            "需要 Playwright/系统浏览器过瑞数动态防护；未安装时无法取数"
        ) from exc


# ---------------------------------------------------------------- 解析
def _check(data: dict[str, Any], *, rows_key: str, where: str) -> tuple[dict[str, Any], list[Any]]:
    """校验响应骨架。骨架不认识就是站点改版（R1），必须立刻响。"""
    if data.get("ok") is False:
        raise SourceBlocked(f"海关接口返回 ok=false（{where}）", detail=json.dumps(data)[:200])
    body = data.get("data")
    if not isinstance(body, dict):
        raise ParseError(f"海关接口响应缺少 data（{where}）")
    rows = body.get(rows_key)
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise ParseError(f"海关接口行集合 {rows_key} 不是数组（{where}）")
    return body, rows


def page_count(body: dict[str, Any]) -> int:
    """总页数。**必须优先用 totalCount**：``queryList`` 的 totalPages 其实是总条数。"""
    total = body.get("totalCount")
    if total is not None:
        try:
            return max(1, math.ceil(int(total) / PAGE_SIZE))
        except (TypeError, ValueError):
            pass
    try:
        return max(1, int(body.get("totalPages") or 1))
    except (TypeError, ValueError):
        return 1


def _subject_key(uscc: str, name: str) -> str:
    """主体键：统一社会信用代码优先，退化到名称哈希（与 normalize 同口径）。"""
    return uscc or name_hash(normalize_name(name))


def credit_label(code: str | None) -> str | None:
    return CREDIT_LEVELS.get(str(code or "").strip().upper() or "")


def format_cursor(tag: str, page: int) -> str:
    """cursor = ``"tag:page"``，语义是**下一次从这里继续**。"""
    return f"{tag}:{page}"


def parse_cursor(cursor: str | None, specs: tuple[ListSpec, ...] = LISTS) -> tuple[int, int]:
    """拆成 (specs 下标, 起始页)。认不出来就从头开始——重跑永远安全。"""
    if not cursor:
        return 0, 1
    tag, _, page = cursor.partition(":")
    tags = [spec.tag for spec in specs]
    try:
        idx = tags.index(tag.strip())
        page_no = max(1, int(page))
    except (ValueError, TypeError):
        log.warning("无法识别的 cursor=%r，从头开始刷新", cursor)
        return 0, 1
    return idx, page_no


def _draft(
    *,
    category: str,
    subject: str,
    scope_parts: list[str],
    level: str | None,
    issued_at: str | None,
    authority: str | None,
    payload: dict[str, Any],
) -> LicenseDraft:
    scope = " · ".join(part for part in scope_parts if part) or None
    return LicenseDraft(
        category=category,
        license_no_raw=subject,
        scope=scope,
        # 名录只公示「当前等级」，没有失效日期；等级码值不认识时记 unknown，不猜。
        status=LicenseStatus.VALID if level else LicenseStatus.UNKNOWN,
        issued_at=issued_at or None,
        expires_at=None,
        authority=authority or None,
        confidence=0.95 if level else 0.8,
        payload=payload,
    )


def credit_draft(row: dict[str, Any], *, tag: str) -> LicenseDraft:
    """一行名录记录 → 信用等级草稿（也用于从报关企业名录补录 认证/常规 两级）。"""
    uscc = str(row.get("socialCreditCode") or "").strip()
    name = str(row.get("fullName") or row.get("nameSaic") or "").strip()
    if tag == "credit_serious":
        code = ""
        level: str | None = SERIOUS_LEVEL
        issued_at = row.get("inTime")
        authority = row.get("depCodeChgName")
        extra = {"inReason": row.get("inReason"), "inCode": row.get("inCode")}
    else:
        code = str(row.get("creditLvl") or "").strip()
        level = credit_label(code)
        issued_at = row.get("creditLvlModfTime")
        authority = row.get("customsCodeName")
        extra = {}
    payload = {
        **row,
        "list": tag,
        "credit_code": code or None,
        "credit_level": level,
        **extra,
    }
    return _draft(
        category=Category.CUSTOMS_CREDIT,
        subject=_subject_key(uscc, name),
        scope_parts=[name, level or f"等级码 {code or '空'}"],
        level=level,
        issued_at=str(issued_at) if issued_at else None,
        authority=str(authority) if authority else None,
        payload=payload,
    )


def declaration_draft(row: dict[str, Any]) -> LicenseDraft:
    """报关企业名录一行 → 报关单位备案草稿。

    名录里没有备案编号，``license_no_raw`` 用「统一社会信用代码/资质类别」复合键：
    只为去重与检索服务，**不是官方编号**（这一点写进 ``caveats``）。
    """
    uscc = str(row.get("socialCreditCode") or "").strip()
    name = str(row.get("fullName") or row.get("nameSaic") or "").strip()
    qua = str(row.get("quaName") or "").strip()
    code = str(row.get("creditLvl") or "").strip()
    level = credit_label(code)
    subject = _subject_key(uscc, name)
    payload = {
        **row,
        "list": "declaration",
        "credit_code": code or None,
        "credit_level": level,
        "qua_name": qua or None,
    }
    return _draft(
        category=Category.CUSTOMS_DECLARATION,
        subject=f"{subject}/{qua or '报关单位'}",
        scope_parts=[name, qua],
        level=level or "报关单位",
        issued_at=None,
        authority=str(row.get("customsCodeName") or "") or None,
        payload=payload,
    )


def row_drafts(row: dict[str, Any], spec: ListSpec) -> list[LicenseDraft]:
    """一行 → 1~2 条草稿。

    报关企业名录的行里同时带着「资质类别」和「信用等级」，而 认证/常规 两级**没有独立名录**，
    所以这两种等级在这里补录一条信用草稿（其余等级已有独立名录，不重复产）。
    """
    if not isinstance(row, dict):
        return []
    if spec.is_credit_list:
        return [credit_draft(row, tag=spec.tag)]
    drafts = [declaration_draft(row)]
    code = str(row.get("creditLvl") or "").strip()
    if code in SUPPLEMENT_CREDIT_CODES:
        drafts.append(credit_draft(row, tag="declaration"))
    return drafts


def index_key(draft: LicenseDraft) -> tuple[str, str]:
    """索引去重键：(主体键, 归一化编号)。"""
    payload = draft.payload if isinstance(draft.payload, dict) else {}
    uscc = str(payload.get("socialCreditCode") or "").strip()
    name = str(payload.get("fullName") or payload.get("nameSaic") or "").strip()
    return _subject_key(uscc, name), draft.license_no_normalized


# ---------------------------------------------------------------- 适配器
class CustomsCreditAdapter(Adapter):
    id = "customs_credit"
    label = "海关企业信用与报关单位备案"
    categories = (Category.CUSTOMS_CREDIT, Category.CUSTOMS_DECLARATION)
    channel = Channel.INDEX
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.USCC)
    # 只声明 BROWSER：cookie 交回 Transport 也复现不了（瑞数的动态查询参数是逐请求算的），
    # 谎报 HTTP 会让编排层以为可以走毫秒级纯 HTTP 通道。
    requires = frozenset({Capability.BROWSER})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 7
    caveats = (
        "索引型源：先 refresh 再查；实时单查入口要过 4 位图形码且后面还有行为风控，本适配器不做",
        "站点的 XHR 需要瑞数脚本现算动态参数，cookie 交回纯 HTTP 无效，只能用页面会话取数",
        "名录只公示「当前等级」，没有有效期字段；信用等级以「最近评定/列入日期」为时间点",
        "认证企业/常规企业没有独立名录，只能从报关企业名录的信用等级列补录（覆盖不全）",
        "报关企业名录不含备案编号，编号字段是「统一社会信用代码/资质类别」复合键，非官方编号",
        "pageSize 服务端硬压 20；queryList 的 totalPages 其实是总条数，页数按 totalCount 算",
    )
    version = "1"

    #: 最近一次 refresh 的续跑点（``"tag:page"``）。
    progress: str | None = None

    async def refresh(self, cursor: str | None, ctx: LookupContext) -> AsyncIterator[LicenseDraft]:
        specs = _specs(ctx.params.get("lists"))
        start_idx, start_page = parse_cursor(cursor, specs)
        interval = float(ctx.params.get("min_interval", MIN_INTERVAL))
        budget = ctx.params.get("max_pages")
        max_pages = int(budget) if budget is not None else None
        pages_done = 0
        last_request_at = 0.0

        ctx.log(
            "海关名录刷新：%s 起（间隔 %.1fs，本次页数上限 %s）",
            format_cursor(specs[min(start_idx, len(specs) - 1)].tag, start_page),
            interval,
            max_pages,
        )

        async with _open_client() as client:
            for idx in range(start_idx, len(specs)):
                spec = specs[idx]
                page = start_page if idx == start_idx else 1

                while True:
                    if max_pages is not None and pages_done >= max_pages:
                        self.progress = format_cursor(spec.tag, page)
                        ctx.log("达到本次页数上限 %s，续跑点 %s", max_pages, self.progress)
                        return

                    self.progress = format_cursor(spec.tag, page)
                    if last_request_at and interval > 0:
                        wait = interval - (time.monotonic() - last_request_at)
                        if wait > 0:
                            await asyncio.sleep(wait)

                    body = {**spec.body, "curPage": str(page), "pageSize": PAGE_SIZE}
                    where = f"{spec.tag} 第 {page} 页"
                    data = await client.post(spec.path, body)
                    last_request_at = time.monotonic()
                    pages_done += 1

                    meta, rows = _check(data, rows_key=spec.rows_key, where=where)
                    total = page_count(meta)
                    ctx.log(
                        "%s 第 %s/%s 页：%s 条（共 %s 条）",
                        spec.label, meta.get("curPage") or page, total, len(rows),
                        meta.get("totalCount"),
                    )

                    for row in rows:
                        for draft in row_drafts(row, spec):
                            yield draft

                    self.progress = format_cursor(spec.tag, page + 1)
                    if not rows or page >= total:
                        break
                    page += 1

        self.progress = None

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        """索引型源不联网：查询由 ``core/indexer.lookup_index`` 负责。"""
        raise SourceUnavailable(
            "海关信用公示平台为索引型源（实时单查要过图形码 + 行为风控），"
            "请先刷新索引（qualiquery index --source customs_credit）"
        )
