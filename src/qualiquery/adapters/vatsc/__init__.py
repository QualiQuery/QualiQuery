"""增值电信业务经营许可证适配器（工信部政务服务平台 · 企业许可查询）。

链路（从 qiyesearch.jsp 内联 JS 逐字确认）：

    GET  /dxxzsp/corpinfo/getCode                  → {"src":"data:image/jpeg;base64,…"}
    POST /dxxzsp/corpinfo/getcorpinfocount.wf      {num, type, code} → flag/c
    POST /dxxzsp/corpinfo/getcorpinfo.wf           {pageNum, pageSize, num, type, code}

验证码由工信部实时服务动态生成，字符数可能变化（包括 7 位）；必须以实际验证码图为准。
本适配器不尝试 OCR 或自动提交猜测，避免误判消耗验证码/触发源站风控。

落地为 ``Capability.MANUAL_ONCE``：首次请求保持源站会话并返回验证码图和 ticket，
用户按图输入后复用原会话提交。验证码输入上限设为 8 个字母/数字，以兼容当前不同长度。
"""

from __future__ import annotations

import logging
import secrets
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
from qualiquery.net.factory import make_transport
from qualiquery.net.transport import ParseError, SourceBlocked, SourceUnavailable, Transport, TransportError

log = logging.getLogger("qualiquery.adapters.vatsc")

BASE = "https://tsm.miit.gov.cn/dxxzsp"
SEARCH_URL = f"{BASE}/xkz/xkzgl/resource/qiyesearch.jsp"
HEADERS = {"Referer": f"{BASE}/", "X-Requested-With": "XMLHttpRequest"}

TICKET_TTL = 180.0     # 3 分钟内有效（验证码本身也有时效）
MAX_TICKETS = 64
_TICKETS: dict[str, tuple[Transport, str, float]] = {}

class CaptchaRequired(TransportError):
    kind = "captcha_required"


def _gc() -> None:
    now = time.monotonic()
    for key, (_t, _n, created) in list(_TICKETS.items()):
        if now - created > TICKET_TTL:
            _TICKETS.pop(key, None)


class VatscAdapter(Adapter):
    id = "vatsc"
    label = "增值电信业务经营许可"
    categories = (Category.VATSC,)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.LICENSE_NO, TargetKind.ENTITY_NAME)
    requires = frozenset({Capability.HTTP, Capability.MANUAL_ONCE})
    captcha_kind = CaptchaKind.IMG_CHAR
    ttl_days = 30
    caveats = (
        "工信部实时验证码长度可能变化（当前可见 7 位）；按图片输入完整字符，ticket 3 分钟有效",
        "按许可证号查最准（如 B1.B2-20235609）；企业名称须与许可记录一致",
        "一条许可可含多个业务种类，结果按业务种类展开",
    )
    version = "3"
    auto_note = "工信部实时查询；需按图输入动态长度验证码（通常一次）"

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        num = ctx.query_value

        ticket_id = str(ctx.params.get("ticket") or "").strip()
        # 粘贴时常带空格，先去掉所有空白（服务器只认字符本身）
        code = "".join(str(ctx.params.get("code") or "").split())

        # ---- 第二步：带 ticket + code 回来 ----
        if ticket_id and code:
            entry = _TICKETS.pop(ticket_id, None)
            if entry is None:
                raise SourceUnavailable("验证码已过期，请重新获取一张")
            transport, saved_num, _created = entry
            keep_alive = False
            try:
                count = await self._count(transport, saved_num, code)
                if count is None:
                    # 允许对同一张图重试：把 ticket 放回去（刷新时效），别让用户白等一次往返
                    _TICKETS[ticket_id] = (transport, saved_num, time.monotonic())
                    keep_alive = True
                    raise SourceBlocked("验证码未通过，可继续用同一张图重试（ticket 已保留）")
                return await self._fetch(transport, saved_num, code, count) if count else []
            finally:
                if not keep_alive:
                    await transport.aclose()

        # ---- 第一步：建会话并取得源站验证码 ----
        _gc()
        transport = await make_transport()
        keep_alive = False
        try:
            await transport.get(
                f"{SEARCH_URL}?type=xuke&num={num}", headers={"Referer": f"{BASE}/"}
            )
            image = await self._code_image(transport)
            if not image:
                raise SourceUnavailable("取验证码失败")
            ticket = secrets.token_hex(8)
            if len(_TICKETS) >= MAX_TICKETS:
                _TICKETS.pop(next(iter(_TICKETS)), None)
            _TICKETS[ticket] = (transport, num, time.monotonic())
            keep_alive = True
            raise CaptchaRequired(
                "需要输入验证码（服务端已保留会话）",
                extra={
                    "ticket": ticket,
                    "image": image,
                    # 实测 20 张图：**固定 7 位**字母/数字混合，区分大小写。
                    # 早先按 6 位提交，59 次全错——长度猜错本身就是必然失败的原因之一。
                    "length": 7,
                    "hint": "7 位字母/数字，区分大小写；3 分钟内有效，输错可继续用同一张图重试",
                    "query": num,
                    # 给前端一个「先免验证码查历史记录」的出口：发放名单能回答
                    # 「有没有拿过、证号是什么」，只是不能证明当前有效性。
                    "alternative": {
                        "channel_id": "vatsc_batch",
                        "label": "许可发放名单（历史批次，免验证码）",
                    },
                },
            )
        finally:
            if not keep_alive:
                await transport.aclose()

    # ---- 验证码 ----
    @staticmethod
    async def _code_image(transport: Transport) -> str:
        resp = await transport.get(f"{BASE}/corpinfo/getCode", headers=HEADERS)
        try:
            data = resp.json()
        except ParseError:
            return ""
        src = str(data.get("src") or "")
        return src if src.startswith("data:") else ""

    @staticmethod
    async def _count(transport: Transport, num: str, code: str) -> int | None:
        resp = await transport.post_form(
            f"{BASE}/corpinfo/getcorpinfocount.wf",
            {"num": num, "type": "xuke", "code": code},
            headers=HEADERS,
        )
        data = resp.json()
        # flag == "0" 是失败（"验证码错误…"），不是成功
        if str(data.get("flag")) == "0":
            return None
        try:
            return int(data.get("c") or 0)
        except (TypeError, ValueError):
            return None

    # ---- 取列表 ----
    @staticmethod
    async def _fetch(transport: Transport, num: str, code: str, count: int) -> list[LicenseDraft]:
        resp = await transport.post_form(
            f"{BASE}/corpinfo/getcorpinfo.wf",
            {
                "pageNum": 1,
                "pageSize": min(50, max(10, count)),
                "num": num,
                "type": "xuke",
                "code": code,
            },
            headers=HEADERS,
        )
        data = resp.json()
        rows = data.get("listyj") or []
        if not isinstance(rows, list):
            raise ParseError("getcorpinfo 返回结构变更：listyj 不是数组")
        drafts: list[LicenseDraft] = []
        for row in rows:
            if isinstance(row, dict):
                drafts.extend(_rows_to_drafts(row))
        return drafts


def _rows_to_drafts(row: dict[str, Any]) -> list[LicenseDraft]:
    """一条许可 → 按业务种类展开（同一张证覆盖多个业务）。"""
    license_no = str(row.get("license_no") or "")
    company = str(row.get("company_name") or "")
    authority = str(row.get("fzjg") or "") or None
    business = row.get("ywzlInfos") or []
    if not isinstance(business, list) or not business:
        return [
            LicenseDraft(
                category=Category.VATSC,
                license_no_raw=license_no,
                scope=company or None,
                status=LicenseStatus.UNKNOWN,
                authority=authority,
                confidence=0.95 if license_no else 0.8,
                payload=row,
            )
        ]
    drafts: list[LicenseDraft] = []
    for item in business:
        if not isinstance(item, dict):
            continue
        scope_parts = [str(item.get("ywzl") or ""), str(item.get("fgfw") or "")]
        drafts.append(
            LicenseDraft(
                category=Category.VATSC,
                license_no_raw=license_no,
                scope=" · ".join([p for p in scope_parts if p]) or company or None,
                status=LicenseStatus.UNKNOWN,
                authority=authority,
                confidence=0.95 if license_no else 0.8,
                payload={"company_name": company, "faren": row.get("faren"), **item},
            )
        )
    return drafts
