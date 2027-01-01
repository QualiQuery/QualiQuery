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

import asyncio
import logging
from typing import Any
from urllib.parse import urlencode

from qualiquery.adapters.base import (
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.adapters.pagination import page_info
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind
from qualiquery.net.transport import ParseError, SourceUnavailable, TransportError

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

# 只共享同一个事件循环中正在进行的相同请求。持久缓存由服务层负责，
# 避免强制刷新仍读到旧结果，或上游某张表失败时缓存一份不完整的名单。
_CACHE: dict[tuple[asyncio.AbstractEventLoop, str], asyncio.Task[dict[str, Any]]] = {}


async def _fetch_page(ctx: LookupContext, url: str) -> dict[str, Any]:
    response = await ctx.transport.get(url, headers=HEADERS)
    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("dataList"), list):
        raise ParseError("网信办返回结构变更，缺少 dataList 列表")
    if data.get("code") not in (0, "0", 200, "200", None):
        raise SourceUnavailable("网信办返回异常状态")
    if not all(isinstance(row, dict) for row in data["dataList"]):
        raise ParseError("网信办记录不是对象")
    return data


async def _shared_page(ctx: LookupContext, url: str) -> dict[str, Any]:
    key = (asyncio.get_running_loop(), url)
    active = _CACHE.get(key)
    if active is not None:
        try:
            return await asyncio.shield(active)
        except asyncio.CancelledError:
            # 发起者超时并关闭自己的 transport，其它请求仍可用各自的上下文重试。
            if not active.cancelled() or asyncio.current_task().cancelling():
                raise
    task = asyncio.create_task(_fetch_page(ctx, url))
    _CACHE[key] = task
    try:
        return await task
    finally:
        if _CACHE.get(key) is task:
            _CACHE.pop(key)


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
        "按类别请求相应列表，每个列表一次最多取 50 条",
        "接口未公开文档，随时可能变更",
    )
    version = "3"

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        wanted = ctx.params.get("categories")
        if isinstance(wanted, str):
            wanted = [wanted]
        paths = [path for path, (category, _, _) in PATHS.items() if not wanted or category in wanted]
        page = max(1, int(ctx.params.get("pageNum") or 1))
        size = min(MAX_PAGE_SIZE, max(1, int(ctx.params.get("pageSize") or MAX_PAGE_SIZE)))
        query = urlencode({"page": page, "pageSize": size, "keyword": ctx.query_value})
        responses = await asyncio.gather(
            *(_shared_page(ctx, f"{BASE}/api/v3/index/{path}?{query}") for path in paths),
            return_exceptions=True,
        )

        drafts: list[LicenseDraft] = []
        seen: set[str] = set()
        pages: list[dict[str, Any]] = []
        for path, data in zip(paths, responses, strict=True):
            if isinstance(data, asyncio.CancelledError):
                raise data
            if isinstance(data, BaseException):
                ctx.failed_paths.append(path)
                ctx.log("cac %s 查询失败：%s", path, data)
                continue
            category, product_field, subject_field = PATHS[path]
            rows = data["dataList"]
            pages.append(page_info(data, len(rows), page, size))
            for i, row in enumerate(rows):
                record_no = str(row.get("recordNo") or "")
                key = record_no or f"{path}:{row.get('id', i)}"
                if key in seen:
                    continue
                seen.add(key)
                drafts.append(
                    _to_draft(row, category=category, product_field=product_field,
                              subject_field=subject_field, path=path)
                )

        if not pages:
            if len(responses) == 1 and isinstance(responses[0], TransportError):
                raise responses[0]
            raise SourceUnavailable("网信办所选列表均未取到：" + "、".join(ctx.failed_paths))
        info = {"returned": len(drafts), "page": page}
        for key in ("truncated", "inconsistent", "unknown_total"):
            if any(p.get(key) for p in pages):
                info[key] = True
        # 去重后不同表的总数不能直接相加，未取到的列表也不能按 0 计入。
        if not ctx.failed_paths and all("total" in p for p in pages):
            if len(pages) == 1 or sum(p["returned"] for p in pages) == len(drafts):
                info["total"] = sum(p["total"] for p in pages)
        ctx.pagination = info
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
        status_basis="source" if status != LicenseStatus.UNKNOWN else "hit",
        issued_at=str(row.get("recordDate")) if row.get("recordDate") else None,
        expires_at=None,  # 接口没有失效日期；注销信息在另一份公告里
        authority=str(authority) if authority else None,
        confidence=0.95 if license_no else 0.8,
        payload={**row, "_path": path},
    )
