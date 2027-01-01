"""重庆信用中国分站 · 行政许可（零验证码、纯 GET）。

这是 `vatsc-alt` 在调研「增值电信实时替代源」时挖出来的一个**通用**入口：
`GET https://nanchuan.xycq.gov.cn/documents/api/cqData/getInfo?dm=<统一社会信用代码>`
返回该主体的全部行政许可（`permit.respinfo.PEM[]`），字段含许可名称/文书号/许可机关/
生效日/截止日/当前状态/许可内容——正好就是「资质矩阵」需要的东西。

**定位**：它是**省站模板**，不是全国口径：
- 只覆盖在重庆登记的主体（统一社会信用代码前 6 位 5001xx）；
- 必须用统一社会信用代码查（企业名查不了）；
- 有频控：连发 6 次后服务端直接断连（Empty reply），所以这里强制串行 + ≥1.5s 间隔。

正因为它带有效期与当前状态，它是唯一能给「食品经营许可」提供**全自动 + 实时**的入口，
所以按渠道挂在市场监管下面，并在 caveats 里把覆盖面写死。
"""

from __future__ import annotations

import logging
from typing import Any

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
from qualiquery.core.normalize import TargetKind
from qualiquery.net.transport import ParseError, SourceUnavailable

log = logging.getLogger("qualiquery.adapters.cq_credit")

API = "https://nanchuan.xycq.gov.cn/documents/api/cqData/getInfo"
HEADERS = {"Referer": "https://nanchuan.xycq.gov.cn/", "Accept": "application/json"}

# 许可名称/内容里的关键词 → 资质类别
CATEGORY_HINTS: tuple[tuple[str, str], ...] = (
    ("增值电信", Category.VATSC),
    ("食品生产", Category.FOOD_PRODUCTION),
    ("食品经营", Category.FOOD_BUSINESS),
    ("医疗器械", Category.MEDICAL_DEVICE_OPS),
    ("网络文化", Category.CULTURE_OPERATION),
)

STATE_OK = ("有效", "正常")
STATE_REVOKED = ("注销", "吊销", "失效", "撤销")


def _classify(name: str, content: str) -> str | None:
    blob = f"{name}{content}"
    for keyword, category in CATEGORY_HINTS:
        if keyword in blob:
            return str(category)
    return None


def _status(raw: str) -> str:
    text = (raw or "").strip()
    if any(k in text for k in STATE_REVOKED):
        return LicenseStatus.REVOKED
    if any(k in text for k in STATE_OK):
        return LicenseStatus.VALID
    return LicenseStatus.UNKNOWN


class CqCreditAdapter(Adapter):
    id = "cq_credit"
    label = "重庆信用中国 · 行政许可"
    categories = (
        Category.FOOD_BUSINESS,
        Category.FOOD_PRODUCTION,
        Category.MEDICAL_DEVICE_OPS,
        Category.VATSC,
        Category.CULTURE_OPERATION,
    )
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.USCC,)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 7
    caveats = (
        "仅覆盖在重庆登记的主体（统一社会信用代码前 6 位 500xxx），不是全国口径",
        "必须用统一社会信用代码查询，企业名称查不了",
        "源站有频控：连发 6 次后直接断连，本适配器强制串行且 ≥1.5s 间隔",
        "只返回该主体已公示的行政许可，未公示不代表没有",
    )
    version = "2"

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        uscc = (ctx.query_value or "").strip().upper()
        if len(uscc) != 18:
            raise SourceUnavailable("该源只支持统一社会信用代码（18 位）查询")

        from urllib.parse import urlsplit

        from qualiquery.core.ratelimit import limiter

        limiter.configure(urlsplit(API).netloc, concurrency=1, min_interval=(1.5, 2.2))

        resp = await ctx.transport.get(f"{API}?dm={uscc}", headers=HEADERS)
        try:
            data = resp.json()
        except ParseError:
            raise
        if not isinstance(data, dict):
            raise ParseError("响应不是 JSON 对象")

        pem = ((data.get("permit") or {}).get("respinfo") or {}).get("PEM")
        if not isinstance(pem, list):
            raise ParseError("permit.respinfo.PEM 不是数组")

        wanted = ctx.params.get("categories")
        if isinstance(wanted, str):
            wanted = [wanted]
        allowed = {str(c) for c in wanted} if wanted else None

        drafts: list[LicenseDraft] = []
        for record in pem:
            if not isinstance(record, dict):
                continue
            name = str(record.get("ADMI_PERM_DECI_WRIT_NAME") or "")
            content = str(record.get("PERM_CONTENT") or "")
            category = _classify(name, content)
            if category is None:
                continue
            if allowed is not None and category not in allowed:
                continue
            status = _status(str(record.get("CRNT_STATE") or ""))
            drafts.append(
                LicenseDraft(
                    category=category,
                    license_no_raw=str(record.get("ADMI_PERM_DECI_WRIT_NO") or ""),
                    scope=" · ".join(
                        [p for p in (name, str(record.get("COUNTERPART") or "")) if p]
                    )
                    or None,
                    status=status,
                    status_basis="source" if status != LicenseStatus.UNKNOWN else "hit",
                    issued_at=str(record.get("PERM_EFF_DATE") or "") or None,
                    expires_at=str(record.get("PERM_END_DATE") or "") or None,
                    authority=str(record.get("PERM_INST") or "") or None,
                    confidence=0.9,
                    payload={**record, "_source": "cq_credit"},
                )
            )
        return drafts


def summarize(records: list[dict[str, Any]]) -> str:
    """给日志/报告用的一句话摘要。"""
    if not records:
        return "无许可记录"
    by_cat: dict[str, int] = {}
    for r in records:
        by_cat[str(r.get("category"))] = by_cat.get(str(r.get("category")), 0) + 1
    return "，".join(f"{k}×{v}" for k, v in sorted(by_cat.items()))
