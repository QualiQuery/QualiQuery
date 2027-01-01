"""网络文化经营许可证（文旅部）适配器 —— 实时查询（LOOKUP）。

**检索入口是实测找出来的，不在 recon 主表里**：`gs.ccm.mct.gov.cn/lic/{id}` 那个公示子站
确实只有详情页（根路径 404、`/lic/` 也不带列表），但它背后的
`zwfw.mct.gov.cn` 政务服务门户有完整的「文化市场经营单位」检索模块::

    GET  https://zwfw.mct.gov.cn/zwfw/wycx/whscjydw/        人看的检索页（机构名称/地区/许可备案证号/市场类型）
    POST /portal/getsm4key                                  → {"code":200,"data":[{"smKey":"<16 字符>"}]}
    POST /portal/whscjydw      data=SM4-ECB(JSON)           → {"pagination":{...},"list":[{id,name,region1}]}
    POST /portal/whscjydwDetail data=SM4-ECB({"id":...})    → {name,number,type,range,validityBeginTime,validityEndTime}

列表只回 `id / name / region1`，**没有证号**，所以必须再打一次详情接口。ids 与公示子站
同源同值（实测 `FF99190B967E83D2E053010A14AC00FB` 两边都是同一家企业）。

加密这关有个坑：接口用国密 SM4-ECB（PKCS#7 + base64，`+`→`@`、`\r`→`#`、`\n`→`!`），
但站点那份 ``sm4.js`` 的 `ROTL` 用了 JS 的**算术**右移，算出的密文和标准 SM4 不一样，
而服务端只认它自己那套。细节与验证见 ``sm4_ecb.py`` 和 ``tests/test_mct_culture.py``。

两级详情（同一 id 的两个官方页面，不是一个猜一个）：

| 来源 | 字段 | 覆盖 |
| --- | --- | --- |
| `/portal/whscjydwDetail` | 名称/证号/市场类型/经营范围/有效期起止 | 该市场类型全量 |
| `gs.ccm.mct.gov.cn/lic/{id}` | 再加 住所/法定代表人/单位类别/注册资本/首次发证日期/发证机关 | 只覆盖已同步到公示子站的记录（实测有 id 回「查询失败！」） |

所以：平台详情是**记录本身**，公示页是**同一记录的加强字段**（证号里带「网文」时才去取，
取不到只记日志、不拖垮整次查询）。

召回口径：源站按名称做的是模糊匹配（实测「卡盟」也能命中「卡盟文化创意（杭州）有限公司」），
本地只保留**归一化名称完全相同**的那条。宁可报「查不到」，也不把名字相近的另一家公司的
证挂到用户头上（``base.py`` 铁律 2）。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, date, datetime
from typing import Any

from qualiquery.adapters._pacing import Pacer
from qualiquery.adapters.base import (
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.adapters.mct_culture.sm4_ecb import decrypt_b64, encrypt_b64
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind, normalize_license_no, normalize_name
from qualiquery.net.transport import ParseError, SourceUnavailable

log = logging.getLogger("qualiquery.adapters.mct_culture")

PORTAL = "https://zwfw.mct.gov.cn"
PUBLICITY = "http://gs.ccm.mct.gov.cn"
LIST_PAGE = f"{PORTAL}/zwfw/wycx/whscjydw/"
KEY_URL = f"{PORTAL}/portal/getsm4key"
SEARCH_URL = f"{PORTAL}/portal/whscjydw"
DETAIL_URL = f"{PORTAL}/portal/whscjydwDetail"
PUBLICITY_URL = PUBLICITY + "/lic/{id}"

HEADERS = {
    "Referer": LIST_PAGE,
    "Origin": PORTAL,
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/plain, */*",
}

#: 网络文化经营许可证对应的「市场类型」取值（源站下拉框里的原文）
MARKET_TYPE = "经营性互联网文化单位"

#: 源站列表页写死一页 15 条
PAGE_SIZE = 15
#: 一次查询最多跟进几条候选。名称检索实测只回 1 条，这里只是防御。
MAX_CANDIDATES = 5
#: 频控下限：1 req/s（sources-recon §C6）。测试里用 ``min_interval=0`` 关掉。
MIN_INTERVAL = 1.0

#: 只有「网文」证才去公示子站取加强字段（其余编号文法的记录公示子站没有）
PUBLICITY_HINT = "网文"

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_LIST1_RE = re.compile(r'<div class="list1">(.*?)</div>', re.S)
_LABEL_RE = re.compile(r"<h2>(.*?)</h2>\s*<h3>(.*?)</h3>", re.S)
_H1_RE = re.compile(r'<div class="list">\s*<h1>(.*?)</h1>', re.S)
#: 「有效期」是「2026-06-09 至 2029-06-08」这种一段区间；直接抓日期，不猜分隔符
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _text(raw_html: str) -> str:
    """去标签 + 折叠空白 + 去掉 ``&nbsp;`` 占位。"""
    text = _TAG_RE.sub("", raw_html)
    text = text.replace("&nbsp;", " ").replace("\ufeff", "")
    return _SPACE_RE.sub(" ", text).strip()


def parse_publicity_detail(html: str) -> dict[str, str] | None:
    """解析公示子站 ``/lic/{id}`` 详情页；「无此记录」的壳子返回 ``None``。

    结构极简、没有嵌套：``<div class="list"><h1>名称</h1></div>`` 加一串
    ``<div class="list1"><h2>标签</h2><h3>值</h3></div>``。

    **判断「有记录」不能搜「查询失败」**：正常页面的隐藏块 ``mod7`` 里也写着
    「查询失败！」（那是给 ``business_id==02102`` 用的兜底文案）。真正的区别是
    正常页有 ``<div id="mod1">`` 和标题 ``<h1>``，无记录页（2,549 B）通篇只有
    一句「查询失败！」。

    值为空的字段（「实际经营地址」「发证机关」实测经常是空的）**不放进结果**，
    这样上层拿到的每个 key 都是「源站确实说过」的字段。
    """
    if 'id="mod1"' not in html:
        return None

    fields: dict[str, str] = {}
    title = _H1_RE.search(html)
    if title:
        name = _text(title.group(1))
        if name:
            fields["名称"] = name
    for block in _LIST1_RE.findall(html):
        pair = _LABEL_RE.search(block)
        if pair is None:
            continue
        label = _text(pair.group(1))
        value = _text(pair.group(2))
        if label and value:
            fields[label] = value
    return fields or None


def split_validity(raw: str | None) -> tuple[str | None, str | None]:
    """从「2026-06-09 至 2029-06-08」里取 (起, 止)；不足两个日期就都返回 ``None``。"""
    dates = _DATE_RE.findall(raw or "")
    if len(dates) < 2:
        return None, None
    return dates[0], dates[1]


def parse_date(raw: str | None) -> date | None:
    """只认 ``YYYY-MM-DD`` 开头（源站字段里也混着「长期」「/」这类值）。"""
    if not raw:
        return None
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", raw.strip())
    if match is None:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def license_status(expires_at: str | None, *, now: datetime) -> str:
    """有效期止 < 今天 → ``expired``；取不到有效期 → ``unknown``（不猜「有效」）。"""
    end = parse_date(expires_at)
    if end is None:
        return LicenseStatus.UNKNOWN
    today = now.astimezone(UTC).date() if now.tzinfo else now.date()
    return LicenseStatus.EXPIRED if end < today else LicenseStatus.VALID


def _normalize_no(raw: str) -> str:
    """证号比对键：``〔〕``/``（）`` 归一 + 去空白 + 去尾部「号」。

    没有直接复用 ``normalize_license_no`` 的单层语义：它不动方头括号，而网文证号
    （``粤网文〔2024〕3363-236号``）恰恰用 ``〔〕``，比对前要先统一成 ``[]``。
    """
    return normalize_license_no(
        raw.replace("〔", "[").replace("〕", "]").replace("（", "(").replace("）", ")")
    )


def _blank(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text if text and text not in {"null", "无"} else None


def _variants(*values: str) -> list[str]:
    """去重后保留原顺序的检索词候选（原文在前，归一化写法在后）。"""
    out: list[str] = []
    for value in values:
        text = (value or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _richness(draft: LicenseDraft) -> tuple[int, float]:
    """字段完整度比较键：先看有没有公示页字段，再看 ``confidence``。"""
    payload = draft.payload if isinstance(draft.payload, dict) else {}
    return (1 if payload.get("publicity") else 0), draft.confidence


def _dedupe(drafts: list[LicenseDraft]) -> list[LicenseDraft]:
    """同一张证在平台里可能有重复条目（实测同一网文证号挂在两个 id 上）。

    按归一化证号合并，保留字段更全的那条（有公示页字段的优先）。没有证号的记录
    不参与合并——那正是「查到了但证号缺失」的情形，合并会凭空吃掉一条。
    不同证号（例如同一家公司既有「（浙）字第…号」又有「浙网文〔…〕…号」）各自保留。
    """
    out: list[LicenseDraft] = []
    seen: dict[str, int] = {}
    for draft in drafts:
        key = draft.license_no_normalized
        if not key:
            out.append(draft)
            continue
        if key in seen:
            index = seen[key]
            if _richness(draft) > _richness(out[index]):
                out[index] = draft
            continue
        seen[key] = len(out)
        out.append(draft)
    return out


class MctCultureAdapter(Adapter):
    id = "mct_culture"
    label = "网络文化经营许可 · 实时查询"
    categories = (Category.CULTURE_OPERATION,)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 30
    caveats = (
        "只覆盖「经营性互联网文化单位」这一个市场类型；互联网上网服务营业场所/娱乐场所等不属于本类别",
        "证号在第二步详情接口里：一次查询 = 1 次取 key + 1 次检索 + 每命中 1 条 1~2 次详情",
        "源站按名称是模糊匹配，本地只认归一化名称完全相同的记录；简称/曾用名会查不到",
        "公示子站 gs.ccm.mct.gov.cn 只覆盖部分记录，取不到时退回平台详情字段（无发证机关/法定代表人）",
        "检索参数用国密 SM4-ECB 包装；无验证码、无登录态",
    )
    version = "2"

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        """缓存键要对齐：市场类型不传也生效，属于默认参数。"""
        return {"market_type": MARKET_TYPE, "max_candidates": MAX_CANDIDATES}

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        field, variants, prematch, matcher = self._build_query(ctx)
        market_type = str(ctx.params.get("market_type") or MARKET_TYPE)
        limit = max(1, int(ctx.params.get("max_candidates") or MAX_CANDIDATES))
        pacer = Pacer(float(ctx.params.get("min_interval", MIN_INTERVAL)))

        key = await self._sm4_key(ctx, pacer)
        rows, query = await self._search_variants(
            ctx, key, market_type=market_type, field=field, variants=variants, pacer=pacer
        )
        if not rows:
            ctx.log("文旅部文化市场库无候选：%s", query)
            return []

        drafts: list[LicenseDraft] = []
        for candidate in rows[:limit]:
            record_id = str(candidate.get("id") or "").strip()
            if not record_id:
                continue
            if not prematch(candidate):
                # 列表行里已带着机构名，名字对不上就没必要再花一次详情请求
                ctx.log("候选名称与查询不符，跳过 id=%s name=%s", record_id, candidate.get("name"))
                continue
            platform = await self._detail(ctx, key, record_id, pacer)
            if platform is None:
                ctx.log("平台详情无此记录 id=%s，跳过", record_id)
                continue
            if not matcher(candidate, platform):
                ctx.log(
                    "候选与查询不匹配，丢弃：查询=%s 候选名称=%s",
                    query, platform.get("name") or candidate.get("name"),
                )
                continue
            publicity = await self._publicity(ctx, record_id, platform, pacer)
            drafts.append(self._to_draft(candidate, platform, publicity, market_type, ctx=ctx))

        if not drafts:
            ctx.log("文旅部文化市场库有候选但无确凿匹配：%s", query)
        return _dedupe(drafts)

    # ---- 检索 ----
    @staticmethod
    def _build_query(ctx: LookupContext):
        """把 Target 映射成源站的检索维度 + 「确凿匹配」判定函数。

        源站只有「机构名称」和「许可备案证号」两个可检索字段（另有地区/市场类型），
        没有统一社会信用代码维度——USCC 目标要明说查不了，不能拿名字凑。

        **检索词必须发原文，不能发 ``ctx.query_value``**：这两个字段在源站库里是
        全角写法（``卡盟文化创意（杭州）有限公司`` / ``浙网文〔2026〕2361-066号``），
        而归一化会把 ``（）``→``()``、``〔〕``→``[]``，发过去就是 0 条——正是
        ``base.py`` 里记的那个坑的镜像版本。所以原文先试；原文 0 条再试归一化写法
        （覆盖用户从半角来源抄来的情况）。两种写法各一次，不猜第三次。
        """
        kind = ctx.target.kind

        if kind is TargetKind.ENTITY_NAME:
            want = normalize_name(ctx.value)

            def pre_name(candidate: dict[str, Any]) -> bool:
                return normalize_name(str(candidate.get("name") or "")) == want

            def match_name(candidate: dict[str, Any], platform: dict[str, Any]) -> bool:
                names = {
                    normalize_name(str(candidate.get("name") or "")),
                    normalize_name(str(platform.get("name") or "")),
                }
                return want in names

            return "name", _variants(ctx.value, ctx.target.normalized), pre_name, match_name

        if kind is TargetKind.LICENSE_NO:
            want_no = _normalize_no(ctx.value)

            def pre_number(candidate: dict[str, Any]) -> bool:
                # 列表里没有证号，这一步判不了，只能等详情回来再比
                return True

            def match_no(candidate: dict[str, Any], platform: dict[str, Any]) -> bool:
                numbers = {
                    _normalize_no(str(platform.get("number") or "")),
                    _normalize_no(str(candidate.get("number") or "")),
                }
                return want_no in numbers

            return "number", _variants(ctx.value, ctx.target.normalized), pre_number, match_no

        raise SourceUnavailable(
            "该源只支持按机构名称或许可证号检索，不支持按统一社会信用代码/域名查询"
        )

    async def _search_variants(
        self,
        ctx: LookupContext,
        key: str,
        *,
        market_type: str,
        field: str,
        variants: list[str],
        pacer: Pacer,
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """按写法变体依次检索，命中即停。返回 (候选行, 实际用的检索词)。"""
        if not variants:
            return [], {field: ""}
        for index, value in enumerate(variants):
            query = {field: value}
            rows = await self._search(ctx, key, market_type=market_type, query=query, pacer=pacer)
            if rows or index == len(variants) - 1:
                return rows, query
            ctx.log("检索词 %r 无结果，换归一化写法再试", value)
        return [], query

    async def _search(
        self,
        ctx: LookupContext,
        key: str,
        *,
        market_type: str,
        query: dict[str, str],
        pacer: Pacer,
    ) -> list[dict[str, Any]]:
        payload = {
            "pageSize": str(PAGE_SIZE),
            "pageNum": "1",
            "name": query.get("name", ""),
            "region1": "",
            "number": query.get("number", ""),
            "typeT": market_type,
        }
        where = f"检索 name={query.get('name')!r} number={query.get('number')!r}"
        body = await self._post_encrypted(ctx, SEARCH_URL, payload, key, pacer)
        data = _decode_envelope(body, key, where=where)
        rows = data.get("list") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ParseError(f"文旅部文化市场库检索响应结构变更：list 缺失（{where}）")
        pagination = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
        ctx.log("文旅部检索 %s：本页 %s 条，源站合计 %s", query, len(rows), pagination.get("total"))
        return [row for row in rows if isinstance(row, dict)]

    async def _detail(
        self, ctx: LookupContext, key: str, record_id: str, pacer: Pacer
    ) -> dict[str, Any] | None:
        body = await self._post_encrypted(ctx, DETAIL_URL, {"id": record_id}, key, pacer)
        if str(body.get("code")) == "204":
            return None
        data = _decode_envelope(body, key, where=f"详情 id={record_id}")
        return data if isinstance(data, dict) else None

    async def _publicity(
        self, ctx: LookupContext, record_id: str, platform: dict[str, Any], pacer: Pacer
    ) -> dict[str, str] | None:
        """公示子站的加强字段。**取不到不算失败**：平台详情已经是一条完整记录。"""
        number = str(platform.get("number") or "")
        if PUBLICITY_HINT not in number:
            ctx.log("证号 %r 不含「网文」，跳过公示页取值", number)
            return None
        await pacer.wait()
        try:
            resp = await ctx.transport.get(
                PUBLICITY_URL.format(id=record_id),
                headers={"Referer": PUBLICITY + "/", "Accept": "text/html,application/xhtml+xml"},
            )
        except SourceUnavailable as exc:
            ctx.log("公示页取不到（不影响记录）：%s", exc.message)
            return None
        try:
            return parse_publicity_detail(resp.text)
        except Exception as exc:  # noqa: BLE001 — 加强字段解析失败不该吃掉整条记录
            log.warning("公示页解析失败 id=%s：%s", record_id, exc)
            return None

    # ---- 加密通道 ----
    async def _sm4_key(self, ctx: LookupContext, pacer: Pacer) -> str:
        await pacer.wait()
        resp = await ctx.transport.post_form(KEY_URL, {}, headers=HEADERS)
        body = resp.json()
        if not isinstance(body, dict) or str(body.get("code")) != "200":
            raise SourceUnavailable(
                f"取不到文旅部接口的 SM4 密钥：{body.get('message') if isinstance(body, dict) else body}"
            )
        rows = body.get("data")
        if not isinstance(rows, list) or not rows or not rows[0].get("smKey"):
            raise ParseError(f"文旅部 SM4 密钥响应结构变更：{body}")
        return str(rows[0]["smKey"])

    async def _post_encrypted(
        self,
        ctx: LookupContext,
        url: str,
        payload: dict[str, Any],
        key: str,
        pacer: Pacer,
    ) -> dict[str, Any]:
        # 与前端 JSON.stringify 同形：键顺序即传入顺序、不转义中文、无空格。
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        await pacer.wait()
        resp = await ctx.transport.post_form(url, {"data": encrypt_b64(text, key)}, headers=HEADERS)
        body = resp.json()
        if not isinstance(body, dict):
            raise ParseError(f"文旅部接口返回不是 JSON 对象：{url}")
        return body

    # ---- 记录组装 ----
    @staticmethod
    def _to_draft(
        candidate: dict[str, Any],
        platform: dict[str, Any],
        publicity: dict[str, str] | None,
        market_type: str,
        *,
        ctx: LookupContext,
    ) -> LicenseDraft:
        rich = publicity or {}
        license_no = str(platform.get("number") or rich.get("编号") or "").strip()
        name = str(platform.get("name") or rich.get("名称") or candidate.get("name") or "").strip()
        validity_begin, validity_end = split_validity(rich.get("有效期"))
        issued_at = (
            rich.get("发证日期")
            or rich.get("首次发证日期")
            or _blank(platform.get("validityBeginTime"))
        )
        expires_at = _blank(platform.get("validityEndTime")) or validity_end

        return LicenseDraft(
            category=Category.CULTURE_OPERATION,
            license_no_raw=license_no,
            scope=name or None,
            status=license_status(expires_at, now=ctx.now),
            status_basis="expiry" if expires_at else "hit",
            issued_at=issued_at,
            expires_at=expires_at,
            authority=rich.get("发证机关") or None,
            confidence=0.95 if (license_no and rich) else (0.9 if license_no else 0.75),
            payload={
                "market_type": market_type,
                "detail_source": "publicity+platform" if rich else "platform",
                "search": candidate,
                "platform": platform,
                "publicity": rich or None,
                "validity_begin": validity_begin,
                # 证书上的经营范围（公示页）比平台字段完整，优先用它
                "range": rich.get("经营范围") or platform.get("range"),
                "legal_representative": rich.get("法定代表人"),
                "address": rich.get("住所"),
                "unit_type": rich.get("单位类别"),
            },
        )


def _decode_envelope(body: dict[str, Any], key: str, *, where: str) -> Any:
    """把 ``{code, data}`` 解成明文 JSON。这里负责区分「查不到」和「没查成」。

    - ``200`` + 密文 → 解密（解不开 = 站点改了协议，``ParseError``）；
    - ``204`` → 无此记录（**不是**失败）；
    - ``400``（参数为空）/ ``500``（服务端内部异常，密文对不上时也是它）→ 没查成。
    """
    code = str(body.get("code"))
    if code == "200" and isinstance(body.get("data"), str) and body["data"]:
        try:
            return json.loads(decrypt_b64(body["data"], key))
        except Exception as exc:  # noqa: BLE001
            raise ParseError(f"文旅部响应解密/解析失败（{where}）：{exc}") from exc
    if code == "204":
        return None
    raise SourceUnavailable(
        f"文旅部文化市场库返回 code={code} message="
        f"{body.get('message') or body.get('msg')}（{where}）"
    )
