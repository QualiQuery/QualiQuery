"""公安联网备案适配器（全国互联网安全管理服务平台）。

链路（全部实测确认，见 docs/research）：

    POST /cyber_portal/captcha/get    {captchaType:"blockPuzzle"}
    POST /cyber_portal/captcha/check  {captchaType, pointJson=AES-ECB(x,y,secretKey), token}
    captchaVerification = AES-ECB( token + "---" + {x,y} , secretKey )   ← 服务端不回传，前端自算
    POST /cyber_portal/query/websearch {maindm|webnm|polnm, captchaVerification}

字段映射（与页面上的三个查询维度一一对应）：
    域名 → maindm；网站名称 → webnm；备案号 → polnm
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
from qualiquery.captcha.aj_captcha import AjCaptcha
from qualiquery.captcha.aj_puzzle import aj_puzzle_solver  # noqa: F401 — 导入即注册
from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.categories import Category
from qualiquery.core.config import config
from qualiquery.core.normalize import Target, TargetKind
from qualiquery.net.transport import ParseError, SourceBlocked

log = logging.getLogger("qualiquery.adapters.mps_beian")

BASE = "https://beian.mps.gov.cn"
HEADERS = {
    "Referer": f"{BASE}/",
    "Origin": BASE,
    "Accept": "application/json, text/plain, */*",
}

FIELD_BY_KIND = {
    TargetKind.DOMAIN: "maindm",
    TargetKind.LICENSE_NO: "polnm",
    TargetKind.ENTITY_NAME: "webnm",
    TargetKind.APP_NAME: "webnm",
}


def _pick_field(target: Target) -> tuple[str, str]:
    field = FIELD_BY_KIND.get(target.kind, "maindm")
    value = target.normalized if target.kind is TargetKind.DOMAIN else target.value
    return field, value


class MpsBeianAdapter(Adapter):
    id = "mps_beian"
    label = "公安联网备案"
    categories = (Category.MPS_BEIAN,)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.DOMAIN, TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.AJ_PUZZLE
    ttl_days = 30
    caveats = (
        "按域名查最准（maindm）；按网站名称查经常因名称不规范而无数据",
        "一次请求只能查一个维度，且必须过拼图验证码",
        "空结果不等于未备案：平台数据存在同步时差",
    )
    version = "2"

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        field, value = _pick_field(ctx.target)
        aj = AjCaptcha(
            transport=ctx.transport,
            prefix=f"{BASE}/cyber_portal",
            captcha_type="blockPuzzle",
            headers=HEADERS,
        )
        verification = await aj.solve_once(retries=max(1, config.captcha.retry_times))

        resp = await ctx.transport.post_json(
            f"{BASE}/cyber_portal/query/websearch",
            {field: value, "captchaVerification": verification},
            headers=HEADERS,
        )
        data = resp.json()
        code = data.get("code")
        payload = data.get("data")

        if code == 200 and isinstance(payload, dict):
            return [self._to_draft(payload, fallback=value)]
        if code == 200 and isinstance(payload, list):
            return [self._to_draft(item, fallback=value) for item in payload if isinstance(item, dict)]
        # 999 + "无数据" 是「负证据」，不是失败
        if code == 999 and "无数据" in str(payload or data.get("msg") or ""):
            ctx.log("公安备案无数据 field=%s value=%s", field, value)
            return []
        if code == 999:
            raise SourceBlocked(f"验证未通过或被拒：{payload or data.get('msg')}")
        raise ParseError(f"未知响应：code={code} msg={data.get('msg')}")

    @staticmethod
    def _to_draft(row: dict[str, Any], *, fallback: str) -> LicenseDraft:
        license_no = str(row.get("polnm") or "")
        scope = row.get("maindm") or row.get("webnm") or fallback
        return LicenseDraft(
            category=Category.MPS_BEIAN,
            license_no_raw=license_no,
            scope=str(scope) if scope else None,
            # 审核时间只能证明有备案记录，没有当前有效性的字段。
            status=LicenseStatus.UNKNOWN,
            issued_at=str(row.get("audittime")) if row.get("audittime") else None,
            expires_at=None,
            authority=str(row.get("department")) if row.get("department") else None,
            confidence=0.95 if license_no else 0.8,
            payload=row,
        )
