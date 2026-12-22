"""医疗器械经营备案 / 许可渠道（国家药监局「数据查询」）。

数据源：``datasearch.nmpa.gov.cn`` 的两个数据集（item id 从站点自己的
``config/NMPA_DATA.json`` 里读出来，不是猜的）：

| dataset | 数据集名 | itemId | 字段 |
| --- | --- | --- | --- |
| ``lic`` | 医疗器械经营企业（许可） | ``ff8080818046502f0180df06de3234d8`` | f0 许可证编号 / f1 企业名称 |
| ``ba`` | 医疗器械经营企业（备案） | ``ff8080818046502f0180df094b2a3506`` | f0 编号 / f1 企业名称 |

字段语义按各自 ``config/<itemId>.json``：许可的详情页有"发证部门 / 发证日期 / 有效期限 /
经营范围"，备案的对应字段是"备案部门 / 备案日期"（**备案本身无有效期**，长期有效至注销）。

取数机制见 ``_page.py``：瑞数 412 → 桥过之后的 JSON 接口仍要应用层 ``sign`` 头，
所以把查询放回站点自己的页面里执行（页内 ``pajax.hasTokenGet``）。
这属于"用公开查询入口"，不是破鉴权——签名仍由站点 JS 自己算。

**列表接口只回 f0/f1 + 一个内部 dataId（f2）**，不含有效期/发证机关，所以：

* ``license_no_raw`` = f0 原文（保留省局文法：``粤深药监械经营许20269854号`` 之类）；
* ``scope`` = 企业名称；
* ``status`` = valid（该记录此刻在公示库里）；有效期与注销状态**没有**在列表层暴露，
  不据此推断 expired/revoked，统一在 ``caveats`` 里说明。

备案与许可**分两个数据集**、语义不同（备案无有效期），所以 ``dataset`` 是显式参数，
默认两个都查（``both``），draft 各自带正确的 category 语义。
"""

from __future__ import annotations

import asyncio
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
from qualiquery.adapters.nmpa_device import _page
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.categories import Category
from qualiquery.core.normalize import TargetKind
from qualiquery.net.transport import SourceBlocked, SourceUnavailable

log = logging.getLogger("qualiquery.adapters.nmpa_device")

# dataset -> (itemId, 数据集名)
DATASETS: dict[str, tuple[str, str]] = {
    "lic": ("ff8080818046502f0180df06de3234d8", "医疗器械经营企业（许可）"),
    "ba": ("ff8080818046502f0180df094b2a3506", "医疗器械经营企业（备案）"),
}
DATASET_ORDER: tuple[str, ...] = ("lic", "ba")

# 这些站更敏感：多数据集串行 + ≥1.5 s 间隔
MIN_INTERVAL = 1.5
PAGE_SIZE = 10  # 站点列表页默认 10 行/页；一次查询看前 10 条足够判定"有没有"


def parse_rows(envelope: Any) -> list[dict[str, Any]]:
    """把站点信封拆成行列表；结构不认识就抛 SourceBlocked（站点改版/被挡要立刻响）。"""
    if not isinstance(envelope, dict):
        raise SourceBlocked("药监局数据查询返回的不是 JSON 对象")
    code = envelope.get("code")
    if str(code) != "200":
        message = envelope.get("message")
        raise SourceBlocked(f"药监局数据查询被拒：code={code} message={message!r}")
    data = envelope.get("data") or {}
    rows = data.get("list")
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise SourceBlocked("药监局数据查询结构变更：data.list 不是数组")
    return [row for row in rows if isinstance(row, dict)]


class NmpaDeviceAdapter(Adapter):
    id = "nmpa_device"
    label = "医疗器械经营备案/许可"
    categories = (Category.MEDICAL_DEVICE_OPS,)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO)
    requires = frozenset({Capability.BROWSER})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 60
    caveats = (
        "瑞数（412）挡的是裸请求；桥能过瑞数，但 JSON 接口还要应用层 sign 头，所以查询在真实页面内执行（每次查询起一次浏览器）",
        "站点风控会波动：同一关键词可能 18 秒返回结果、也可能 50 秒后直接 blocked——blocked 时不要当成「无此资质」",
        "列表接口只回 编号 + 企业名称（+ 内部 dataId），不含发证部门/发证日期/有效期/经营范围；有效期在详情页，本适配器不取",
        "备案与许可是两个数据集：备案（ba）本身无有效期（长期有效至注销），许可（lic）有效期 5 年，判断到期要看详情页",
        "按企业名称检索是模糊匹配，站点返回 total 上限 4000；精确到具体门店请用许可证编号查",
    )
    version = "1"

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        return {"dataset": "both", "page_size": PAGE_SIZE}

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        dataset = str(ctx.params.get("dataset") or "both").strip().lower()
        if dataset == "both":
            wanted = DATASET_ORDER
        elif dataset in DATASETS:
            wanted = (dataset,)
        else:
            raise SourceUnavailable(f"未知的 dataset={dataset!r}，只支持 {[*DATASET_ORDER, 'both']}")

        keyword = ctx.query_value
        page_size = int(ctx.params.get("page_size") or PAGE_SIZE)
        drafts: list[LicenseDraft] = []

        for index, key in enumerate(wanted):
            item_id, item_label = DATASETS[key]
            if index:
                await asyncio.sleep(MIN_INTERVAL)
            envelope = await self._query(ctx, item_id=item_id, keyword=keyword, page_size=page_size)
            rows = parse_rows(envelope)
            ctx.log("药监 %s：%s 条（keyword=%s）", item_label, len(rows), keyword)
            for row in rows:
                drafts.append(self._to_draft(row, dataset=key))
        return drafts

    @staticmethod
    async def _query(ctx: LookupContext, *, item_id: str, keyword: str, page_size: int) -> Any:
        try:
            return await _page.query_list(
                item_id,
                keyword,
                page_size=page_size,
                channel=ctx.params.get("browser_channel"),
                wait_ms=int(ctx.params.get("wait_ms") or 6000),
                retries=int(ctx.params.get("retries") or 2),
            )
        except _page.PageUnavailable as exc:
            raise SourceUnavailable(f"药监局数据查询需要真浏览器：{exc}") from exc

    @staticmethod
    def _to_draft(row: dict[str, Any], *, dataset: str) -> LicenseDraft:
        license_no = str(row.get("f0") or "").strip()
        company = str(row.get("f1") or "").strip()
        return LicenseDraft(
            category=Category.MEDICAL_DEVICE_OPS,
            license_no_raw=license_no,
            scope=company or None,
            # 记录此刻在公示库里 → 有效。有效期/注销状态列表层未暴露，不据此推断
            # 列表层不暴露有效期与注销状态：出现在公示库只说明「有这条记录」，
            # 不能据此断言「当前有效」。有效期在详情页，本适配器不取，所以落 UNKNOWN。
            status=LicenseStatus.UNKNOWN,
            issued_at=None,
            expires_at=None,
            authority=None,
            confidence=0.9 if license_no else 0.7,
            payload={**row, "dataset": dataset, "item_name": DATASETS[dataset][1]},
        )
