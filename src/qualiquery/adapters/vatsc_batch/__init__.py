"""增值电信「许可证发放名单」索引渠道（INDEX）。

与实时查询是**两个不同口径**，不能互相替代：

| 渠道 | 回答的问题 | 特点 |
| --- | --- | --- |
| `miit/vatsc`（实时） | 这张证**现在**还有效吗？ | 过验证码，反映当下状态 |
| `miit/vatsc_batch`（名单） | 这家公司**历史上批过**这张证吗？ | 无需验证码、永久可查；但申请过就一直在，体现不出过期/注销 |

名单页实测：`GET /dxxzsp/help/noticeDetail.jsp?id=571` 直接返回 ~600KB 静态表格，
一次公告 200–300 条，字段为 序号 / 公司名称 / 申请事项 / 许可证编号，并带
「首次申请 / 续期 / 变更」小节标题。公告 id 是稀疏的（571、575、569、530 有内容，
572、570、560 是空壳），所以刷新要按区间扫描并跳过空壳。
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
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
from qualiquery.core.normalize import TargetKind, name_hash, normalize_name
from qualiquery.net.transport import ParseError, TransportError

log = logging.getLogger("qualiquery.adapters.vatsc_batch")

BASE = "https://tsm.miit.gov.cn/dxxzsp"
NOTICE_URL = f"{BASE}/help/noticeDetail.jsp?id={{id}}"

LICENSE_RE = re.compile(r"[A-Za-z合字]{1,4}\s?\d?(?:\.B\d)?-\d{8}")
SECTION_HINT = ("首次申请", "续期", "变更", "注销", "名单")


def _cells(row_html: str) -> list[str]:
    out = []
    for raw in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, re.S):
        text = re.sub(r"<[^>]+>", "", raw)
        text = re.sub(r"\s+", " ", text).strip()
        out.append(text)
    return out


def parse_notice(html: str) -> list[dict[str, Any]]:
    """把公告页解析成记录列表。返回字段：company / item(申请事项) / license_no / section。"""
    rowsOut: list[dict[str, Any]] = []
    section = ""
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        cells = _cells(row)
        if not cells:
            continue
        joined = " ".join(cells)
        # 小节标题行：只有 1-2 个 cell，且含"申请/续期/变更/名单"字样
        if len(cells) <= 2 and any(h in joined for h in SECTION_HINT) and not LICENSE_RE.search(joined):
            section = joined.strip()
            continue
        license_no = ""
        for cell in cells:
            m = LICENSE_RE.search(cell)
            if m:
                license_no = m.group(0).replace(" ", "")
                break
        if not license_no:
            continue
        # 公司名称 = 许可证号所在格之前、且不是纯数字的第一个非空 cell
        idx = next((i for i, c in enumerate(cells) if license_no in c.replace(" ", "")), len(cells) - 1)
        company = ""
        for cell in cells[:idx]:
            if cell and not cell.isdigit():
                company = cell
                break
        item_parts = [c for c in cells[:idx] if c and not c.isdigit() and c != company]
        rowsOut.append(
            {
                "company": company,
                "item": " / ".join(item_parts) or section,
                "license_no": license_no,
                "section": section,
            }
        )
    return rowsOut


def _status_for(section: str | None) -> str:
    """按名单分节判定状态。

    分节标题本身就是语义：只有「注销申请批准名单」能给出**确定**结论（已注销）；
    其余分节只说明「曾获批」，有效期不在名单里，所以保持 unknown。
    """
    if section and "注销" in str(section):
        return LicenseStatus.REVOKED
    return LicenseStatus.UNKNOWN


class VatscBatchAdapter(Adapter):
    id = "vatsc_batch"
    label = "增值电信许可 · 发放名单"
    categories = (Category.VATSC,)
    channel = Channel.INDEX
    target_kinds = (TargetKind.LICENSE_NO, TargetKind.ENTITY_NAME)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.NONE
    ttl_days = 365
    caveats = (
        "这是《许可证发放名单》批次记录，不是实时状态：申请过就会一直存在，体现不出过期/注销",
        "要判断当前有效性请用「增值电信许可 · 实时查询」（需要过一次验证码）",
        "公告 id 是稀疏的，刷新按区间扫描并跳过空壳页",
    )
    version = "2"
    progress: str | None = None
    failed_notices: tuple[int, ...] = ()

    async def refresh(self, cursor: str | None, ctx: LookupContext) -> AsyncIterator[LicenseDraft]:
        """按公告 id 从新到旧扫描。

        ``cursor`` = 上次已覆盖到的**最大** id（水位线）。增量刷新时只扫它之上新增的公告；
        没有水位线（首次/--full）就按 ``scan`` 扫一段。
        """
        self.progress = cursor
        self.failed_notices = ()
        start = int(ctx.params.get("start") or 600)
        if cursor:
            floor = int(cursor) + 1
            start = max(start, floor)
        else:
            scan = int(ctx.params.get("scan") or 40)
            floor = max(1, start - scan)
        log.info("发放名单刷新：id %s -> %s", start, floor)

        for nid in range(start, floor - 1, -1):
            url = NOTICE_URL.format(id=nid)
            try:
                resp = await ctx.transport.get(url, headers={"Referer": f"{BASE}/"})
            except TransportError as exc:
                # 单个公告页抽风（500/超时）不该杀掉整轮扫描
                self.failed_notices += (nid,)
                log.warning("公告 %s 抓取失败，保留原水位：%s", nid, exc.message)
                continue
            try:
                rows = parse_notice(resp.text)
            except Exception as exc:  # noqa: BLE001
                raise ParseError(f"公告 {nid} 解析失败：{exc}") from exc
            if not rows:
                continue
            log.info("公告 %s：%s 条", nid, len(rows))
            for row in rows:
                yield LicenseDraft(
                    category=Category.VATSC,
                    license_no_raw=row["license_no"],
                    scope=row["company"] or None,
                    # 发放名单只有「发放过」这件事，没有有效期也没有注销信息。
                    # 早先标成 VALID 会让人把 2019 年的记录读成「当前有效」，所以改成 UNKNOWN，
                    # 并在 payload 里写明原因，让前端显示成「未知（名单无有效期）」而不是「有效」。
                    # 例外：分节标题里带「注销」的（实测 2,306 条）可以**确定**已注销。
                    status=_status_for(row.get("section")),
                    authority=None,
                    confidence=0.9,
                    payload={
                        **row,
                        "batch": f"notice:{nid}",
                        "status_note": (
                            "该许可证出现在「注销申请批准名单」中，已被注销"
                            if _status_for(row.get("section")) == LicenseStatus.REVOKED
                            else "发放名单仅记录曾获批，不含有效期；未注销不代表当前有效"
                        ),
                    },
                )
        # 只有连续覆盖的区间才能推进水位，已写入的公告可在下轮安全重放。
        if not self.failed_notices:
            self.progress = str(start)

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        """索引型源不联网：查询由 ``core/indexer.lookup_index`` 负责。"""
        from qualiquery.net.transport import SourceUnavailable

        raise SourceUnavailable("该源为索引型，请先刷新索引（qualiquery index --source vatsc_batch）")


def index_key(draft: LicenseDraft) -> tuple[str, str]:
    """索引去重键：(归一化公司名, 许可证号)。"""
    scope = draft.scope or ""
    return normalize_name(scope) or name_hash(scope), draft.license_no_normalized
