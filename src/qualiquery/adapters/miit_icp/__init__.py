"""工信部 ICP 备案适配器（P0）。

整条链路已在本机实测通过，**不需要浏览器**：

    auth → 取校验图 → 求解偏移 → checkImage 换 sign → queryByCondition

与参考项目 ``ICP_Query`` 的关系（docs/DESIGN.md §14）：
- 沿用：三段式接口顺序、``authKey = md5("testtest" + 毫秒时间戳)``、滑块算法思路；
- 重写：去掉 aiohttp 单类与硬编码 JWT（原 ``self.sign`` 已失效，实测会返回
  ``{"code":500,"msg":"服务器异常"}``）、失败分类结构化、证据由编排层统一落库。
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from qualiquery.adapters.base import (
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.adapters.miit_icp.client import TYPE_MAP, MiitIcpClient, build_challenge
from qualiquery.captcha.base import CaptchaKind, get_solver
from qualiquery.captcha.slider import SliderGapSolver
from qualiquery.core.categories import Category
from qualiquery.core.config import config
from qualiquery.core.normalize import TargetKind
from qualiquery.net.transport import ParseError, SourceBlocked, SourceUnavailable, Transport

log = logging.getLogger("qualiquery.adapters.miit_icp")

APP_SERVICE_TYPES = {6: "app", 7: "mapp", 8: "kapp"}


class MiitIcpAdapter(Adapter):
    id = "miit_icp"
    label = "工信部 ICP 备案"
    categories = (Category.ICP_BEIAN,)
    channel = Channel.LOOKUP
    target_kinds = (TargetKind.DOMAIN, TargetKind.ENTITY_NAME, TargetKind.LICENSE_NO, TargetKind.APP_NAME)
    requires = frozenset({Capability.HTTP})
    captcha_kind = CaptchaKind.SLIDER_GAP
    ttl_days = 30
    caveats = (
        "接口为工信部政务服务平台的前端接口，非公开文档，随时可能变更",
        "单页最多 26 条；深翻页受服务端限制",
        "空结果不等于未备案：公示存在时间差",
    )
    version = "2"

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        return {"icp_type": "web", "pageNum": 1, "pageSize": 10}

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        icp_type = str(ctx.params.get("icp_type") or _guess_type(ctx))
        page_num = ctx.params.get("pageNum")
        page_size = ctx.params.get("pageSize") or 10
        data = await query_raw(
            icp_type,
            ctx.query_value,
            page_num=page_num,
            page_size=page_size,
            transport=ctx.transport,
        )
        rows = (data.get("params") or {}).get("list") or (data.get("params") or {}).get("records") or []

        # 主域查不到时退回原始子域再试一次：少数站点是按 host 单独登记的。
        # 只在「域名输入 + 有更具体的主机名 + 首查为空」时触发，最多多打一次。
        target = ctx.target
        if (
            not rows
            and target.kind is TargetKind.DOMAIN
            and target.host
            and target.host != target.normalized
        ):
            ctx.log("主域 %s 无结果，退回原始主机 %s 重试", target.normalized, target.host)
            data = await query_raw(
                icp_type,
                target.host,
                page_num=page_num,
                page_size=page_size,
                transport=ctx.transport,
            )
        rows = (data.get("params") or {}).get("list") or (data.get("params") or {}).get("records") or []
        is_black = icp_type.startswith("b")
        black_semantics: str | None = None
        # 违法违规查询（bweb）上游**不分页**：通常直接把结果放在 params 中，
        # 例如 {"domainName": ..., "blackListLevel": 2}，而不是返回 list。
        # 关键语义：blackListLevel=2 是「本次官方响应未列入名单」，不是「没有数据」，
        # 更不能把它伪装成 0 条结果。我们把它落成一条低置信度的 not_listed 记录，
        # 同时保留观测语义，避免用户把一次查询误读为永久安全承诺。
        if is_black and not rows:
            single = dict(data.get("params") or {})
            level = single.get("blackListLevel")
            if level in (2, "2"):
                black_semantics = "not_listed"
                rows = [single]
            elif single.get("domainName") or level is not None:
                # 其它码值的官方含义尚未稳定确认；先按命中风险记录，
                # 让用户看到原始等级，而不是因未知码值丢掉潜在风险。
                black_semantics = "listed"
                rows = [single]
            else:
                # 成功响应但没有结构化对象时也不要返回空白；这是“未给出可判定结果”，
                # 与“未列入”严格区分，且 confidence 更低。
                black_semantics = "unknown"
                rows = [{
                    "domainName": ctx.query_value,
                    "blackListLevel": None,
                    "_qualiquery_semantics": "unknown",
                }]

        if not is_black:
            from qualiquery.adapters.pagination import page_info

            params = data.get("params")
            if not isinstance(params, dict) or not isinstance(rows, list):
                raise ParseError("备案响应缺少分页对象或记录列表")
            if not isinstance(params.get("list"), list) and not isinstance(params.get("records"), list):
                raise ParseError("备案响应缺少记录列表")
            ctx.pagination = page_info(params, len(rows), page_num or 1, page_size)
        return [self._to_draft(row, is_black, black_semantics) for row in rows]

    @staticmethod
    def _to_draft(
        row: dict[str, Any], is_black: bool, black_semantics: str | None = None
    ) -> LicenseDraft:
        license_no = row.get("mainLicence") or row.get("serviceLicence") or ""
        scope = row.get("domain") or row.get("domainName") or row.get("serviceName") or row.get("appName") or row.get("miniAppName")
        semantic = black_semantics or row.get("_qualiquery_semantics")
        if is_black and semantic == "not_listed":
            status = LicenseStatus.NOT_LISTED
        else:
            # 名单条目也没有给出备案被注销的结论，保留名单等级供复核。
            # ICP 备案**没有有效期**，源站也不返回「是否有效」。
            # 早先这里给 VALID，等于把「查到了」写成「现在有效」——专业尽调一眼就能挑出来。
            # 命中本身不等于有效：备案是长期记录，吊销/注销不在条目的字段里。
            status = LicenseStatus.UNKNOWN
        payload = dict(row)
        if is_black:
            payload["qualiquery_result"] = {
                "semantic": semantic or "listed",
                "explanation": {
                    "not_listed": "本次官方响应未将目标列入违法违规名单；不代表永久安全或覆盖所有监管口径。",
                    "unknown": "官方响应未提供可判定的名单等级；请结合其它来源和最新观测时间判断。",
                    "listed": "官方响应返回了违法违规名单相关记录，请打开原始字段核对名单等级。",
                }.get(semantic or "listed", "请核对官方原始字段。"),
            }
        confidence = 0.65 if semantic == "not_listed" else 0.45 if semantic == "unknown" else (0.95 if license_no else 0.8)
        return LicenseDraft(
            category=Category.ICP_BEIAN,
            license_no_raw=str(license_no or ""),
            scope=str(scope) if scope else None,
            status=status,
            status_basis="source" if status == LicenseStatus.NOT_LISTED else "hit",
            issued_at=str(row.get("updateRecordTime")) if row.get("updateRecordTime") else None,
            authority="工业和信息化部 / 各省通信管理局",
            confidence=confidence,
            payload=payload,
        )


def _guess_type(ctx: LookupContext) -> str:
    """没显式给类型时按输入形态猜：域名 → web，其余 → web。"""
    if ctx.target.kind is TargetKind.DOMAIN:
        return "web"
    return "web"


def _save_failed(params: dict[str, Any], reason: str) -> None:
    cfg = config.captcha
    if not cfg.save_failed_img:
        return
    import base64

    base = Path(cfg.save_failed_img_path)
    for name in ("big", "small"):
        (base / name).mkdir(parents=True, exist_ok=True)
    token = f"{int(asyncio.get_event_loop().time() * 1000)}"
    for folder, api_key in (("big", "bigImage"), ("small", "smallImage")):
        raw = params.get(api_key)
        if not raw:
            continue
        try:
            (base / folder / f"{token}.jpg").write_bytes(base64.b64decode(raw.split(",")[-1]))
        except Exception:  # noqa: BLE001
            log.debug("保存失败验证码图失败", exc_info=True)
    (base / f"{token}.reason").write_text(reason, encoding="utf-8")


async def query_raw(
    icp_type: str,
    search: str,
    *,
    page_num: str | int | None = None,
    page_size: str | int | None = None,
    transport: Transport | None = None,
    proxy: str | None = None,
) -> dict[str, Any]:
    """走完验证码链路并返回**上游原始结构**（供 ``/api/icp/{type}`` 直通使用）。

    失败一律抛 ``SourceBlocked`` / ``SourceUnavailable`` / ``ParseError``，
    由调用方决定是降级还是报错。
    """
    if icp_type not in TYPE_MAP:
        raise ValueError(f"不支持的查询类型: {icp_type}")
    service_type, is_black = TYPE_MAP[icp_type]

    if not config.captcha.enable:
        raise SourceUnavailable(
            "配置中已禁用验证码求解。工信部接口当前必须通过校验图才能查询，"
            "请把 captcha.enable 设为 true。"
        )

    own_transport = transport is None
    client_transport = transport or Transport(proxy=proxy)
    try:
        client = MiitIcpClient(client_transport)
        solver = get_solver(CaptchaKind.SLIDER_GAP)
        if solver is None:
            raise SourceUnavailable("滑块求解器未注册")

        uuid = ""
        sign = ""
        last_reason = "未知原因"
        for attempt in range(1, max(1, config.captcha.retry_times) + 1):
            params = await client.get_challenge()
            uuid = str(params.get("uuid") or "")
            challenge = build_challenge(params)
            if isinstance(solver, SliderGapSolver):
                outcome = await asyncio.to_thread(solver.solve_verbose, challenge)
                solution = outcome.solution
                if solution is not None:
                    log.info(
                        "滑块求解成功 attempt=%s offset=%s %.1fms",
                        attempt,
                        solution.value,
                        outcome.elapsed_ms,
                    )
                else:
                    last_reason = outcome.reason or "求解失败"
            else:  # pragma: no cover — 其他 solver 走同步接口
                solution = solver.solve(challenge)
                last_reason = "求解失败"

            if solution is None:
                _save_failed(params, last_reason)
                continue
            if not uuid:
                raise ParseError("校验图响应缺少 uuid")
            try:
                sign = await client.verify(uuid, str(solution.value))
            except SourceBlocked as exc:
                last_reason = exc.message
                _save_failed(params, last_reason)
                continue
            break
        else:
            raise SourceBlocked(f"连续 {config.captcha.retry_times} 次验证码未通过：{last_reason}")

        if not is_black:
            payload: dict[str, Any] = {
                "pageNum": str(page_num or ""),
                "pageSize": str(page_size or ""),
                "unitName": search,
                "serviceType": service_type,
            }
            data = await client.query(uuid, sign, payload)
        else:
            payload = (
                {"domainName": search}
                if icp_type == "bweb"
                else {"serviceName": search, "serviceType": service_type}
            )
            data = await client.query_black(uuid, sign, payload, is_web=icp_type == "bweb")

        if data.get("success") is False or data.get("code") == 500:
            raise SourceUnavailable(f"上游返回错误：{data.get('msg') or '服务器异常'}")

        # APP / 小程序 / 快应用需要逐条补详情（参考项目同款行为）
        rows = (data.get("params") or {}).get("list") or []
        if service_type in APP_SERVICE_TYPES and rows:
            await _enrich_details(client, rows, service_type, uuid, sign)
        return data
    finally:
        if own_transport:
            await client_transport.aclose()


async def _enrich_details(
    client: MiitIcpClient, rows: list[dict[str, Any]], service_type: int, uuid: str, sign: str
) -> None:
    """并发补全详情。失败时保留原始行，不中断整批（与参考项目一致）。"""
    limit = max(1, config.system.detail_concurrency)
    sem = asyncio.Semaphore(limit)

    async def one(row: dict[str, Any]) -> None:
        data_id = row.get("dataId")
        if not data_id:
            return
        async with sem:
            try:
                detail = await client.detail(str(data_id), service_type, uuid, sign)
                if detail.get("success") and isinstance(detail.get("params"), dict):
                    row.update(detail["params"])
            except Exception as exc:  # noqa: BLE001
                log.warning("详情补全失败 dataId=%s err=%s", data_id, exc)

    await asyncio.gather(*(one(row) for row in rows))


def icp_types() -> list[dict[str, Any]]:
    labels = {
        "web": "网站",
        "app": "APP",
        "mapp": "小程序",
        "kapp": "快应用",
        "bweb": "违法违规网站",
        "bapp": "违法违规 APP",
        "bmapp": "违法违规小程序",
        "bkapp": "违法违规快应用",
    }
    return [
        {"type": key, "label": labels[key], "black": TYPE_MAP[key][1], "serviceType": TYPE_MAP[key][0]}
        for key in TYPE_MAP
    ]
