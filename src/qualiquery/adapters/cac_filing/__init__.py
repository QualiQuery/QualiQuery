"""网信办「互联网新技术新应用信息服务备案」适配器（实时查询）。

**为什么是实时而不是索引**：这个源的 v3 接口支持 ``keyword`` 过滤，且**没有验证码**：

    GET /api/v3/index/{path}?page=1&pageSize=N&keyword=腾讯

实测五类都支持：``alg-ngs``(算法) / ``alg-gs``(深度合成) / ``bc``(区块链) /
``llm``(生成式AI备案) / ``llmr``(生成式AI登记)。所以按公司名/编号/产品名直接查即可，
不需要把 1.6 万条爬到本地，也就不存在「索引怎么更新、要不要单独开个仓库维护」的问题。

坑（都是实测出来的，写在这里免得后人再踩）：
1. ``pageSize`` 上限 50，超过会**静默截断**成 50（不报错）；
2. ``page`` 从 1 开始，传 0/-1 会被夹回第 1 页；
3. 用 ``k`` / ``subjectName`` / ``name`` 做参数**不会过滤**（返回全量 total），只有 ``keyword`` 生效；
4. ``status`` 除 ``PASS`` 外还有 ``PASS_UPDATE``（仍有效）与 ``PASS_DEACTIVATE``（已注销）。
"""

from __future__ import annotations

import logging
import time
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
from qualiquery.net.transport import ParseError

log = logging.getLogger("qualiquery.adapters.cac_filing")

BASE = "https://beian.cac.gov.cn"
HEADERS = {"Referer": f"{BASE}/", "Accept": "application/json, text/plain, */*"}

# path → (category, 产品名字段, 主体名字段)
PATHS: dict[str, tuple[str, str, str]] = {
    "alg-ngs": (Category.ALGORITHM, "algName", "subjectName"),
    "alg-gs": (Category.DEEP_SYNTHESIS, "algName", "subjectName"),
    "bc": (Category.BLOCKCHAIN, "serviceName", "subjectName"),
    "llm": (Category.GENAI, "modelName", "subjectName"),
    "llmr": (Category.GENAI, "modelName", "subjectName"),
}

VALID_STATUSES = frozenset({"PASS", "PASS_UPDATE"})
REVOKED_STATUSES = frozenset({"PASS_DEACTIVATE"})

MAX_PAGE_SIZE = 50

# 单次查询会打五类接口，而用户往往连着点几个口径。给关键词做一个短 TTL 的全量缓存，
# 避免同一家公司被重复打五遍（只缓存原始结果，过滤在内存里做）。
_CACHE: dict[str, tuple[float, list[LicenseDraft]]] = {}
_CACHE_TTL = 60.0


class CacFilingAdapter(Adapter):
    id = "cac_filing"
    label = "网信办 · 算法/深合成/生成式AI/区块链备案"
    categories = (
        Category.ALGORITHM,
        Category.DEEP_SYNTHESIS,
        Category.GENAI,
        Category.BLOCKCHAIN,
    )
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO, TargetKind.APP_NAME)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 15
    caveats = (
        "按主体名称 / 备案编号 / 产品名做关键词模糊匹配，未命中不代表未备案（可能名称写法不同）",
        "五类备案分属五个列表，一次查询会并发打五次接口",
        "接口未公开文档，随时可能变更",
    )
    version = "2"

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        keyword = ctx.query_value
        wanted = ctx.params.get("categories")
        if isinstance(wanted, str):
            wanted = [wanted]

        cached = _CACHE.get(keyword)
        if cached and time.monotonic() - cached[0] < _CACHE_TTL:
            drafts = cached[1]
        else:
            drafts = await self._fetch_all(ctx, keyword)
            _CACHE[keyword] = (time.monotonic(), drafts)

        if not wanted:
            return drafts
        allowed = {str(c) for c in wanted}
        return [d for d in drafts if str(d.category) in allowed]

    async def _fetch_all(self, ctx: LookupContext, keyword: str) -> list[LicenseDraft]:
        drafts: list[LicenseDraft] = []
        seen: set[str] = set()
        failures = 0

        for path, (category, product_field, subject_field) in PATHS.items():
            url = f"{BASE}/api/v3/index/{path}?page=1&pageSize={MAX_PAGE_SIZE}&keyword={keyword}"
            try:
                resp = await ctx.transport.get(url, headers=HEADERS)
            except Exception as exc:  # noqa: BLE001 — 单类失败不该拖垮整次查询
                failures += 1
                ctx.log("cac %s 查询失败：%s", path, exc)
                continue
            try:
                data = resp.json()
            except ParseError:
                failures += 1
                continue
            rows = data.get("dataList") or []
            if not isinstance(rows, list):
                raise ParseError(f"{path} 返回结构变更：dataList 不是数组")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                record_no = str(row.get("recordNo") or "")
                key = record_no or f"{path}:{row.get('id')}"
                if key in seen:
                    continue
                seen.add(key)
                drafts.append(
                    _to_draft(row, category=category, product_field=product_field,
                              subject_field=subject_field, path=path)
                )

        if failures == len(PATHS):
            from qualiquery.net.transport import SourceUnavailable

            raise SourceUnavailable("网信办五类备案接口全部请求失败")
        return drafts


def _to_draft(
    row: dict[str, Any], *, category: str, product_field: str, subject_field: str, path: str
) -> LicenseDraft:
    subject = str(row.get(subject_field) or "")
    product = str(row.get(product_field) or "")
    scope = " · ".join([p for p in (subject, product) if p]) or None
    license_no = str(row.get("recordNo") or "")
    raw_status = str(row.get("status") or "").strip().upper()
    status = (
        LicenseStatus.VALID
        if raw_status in VALID_STATUSES
        else LicenseStatus.REVOKED
        if raw_status in REVOKED_STATUSES
        else LicenseStatus.UNKNOWN
    )
    authority = row.get("filingDepart") or row.get("registrationDepart")
    return LicenseDraft(
        category=category,
        license_no_raw=license_no,
        scope=scope,
        status=status,
        issued_at=str(row.get("recordDate")) if row.get("recordDate") else None,
        expires_at=None,  # 接口没有失效日期；注销信息在另一份公告里
        authority=str(authority) if authority else None,
        confidence=0.95 if license_no else 0.8,
        payload={**row, "_path": path},
    )
