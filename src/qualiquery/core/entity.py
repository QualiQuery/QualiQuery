"""一键全查：一个输入 → 该主体的全部资质。

三条入口路径（`normalize` 已经能分辨）：
- **域名** → 先查 ICP 备案拿「主办单位」，再用这个名称查其余口径；
- **企业名称** → 直接扇形展开；
- **统一社会信用代码** → 直接扇形展开（部分口径只认 USCC）。

设计取舍：
1. **真并发**，但加信号量（默认 4）。上游有站点级频控，无限并发只会把源站惹毛。
2. **每源独立超时**（默认 25s），失败只让该条降级，不影响整份结果——用户要的是
   「能看到多少算多少」，不是「一个慢源拖垮全部」。
3. **不落库**：这是聚合视图，不是新的证据。单条记录的观测时间由各自的 `quick_query` 给出。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from qualiquery.adapters.base import Capability
from qualiquery.adapters.registry import get_adapter
from qualiquery.core.institutions import INSTITUTIONS, Channel, Institution, SourceSpec
from qualiquery.core.normalize import TargetKind, normalize_name, parse_target
from qualiquery.core.service import quick_query

log = logging.getLogger("qualiquery.entity")

DEFAULT_TIMEOUT = 25.0
DEFAULT_TOTAL_TIMEOUT = 90.0
DEFAULT_CONCURRENCY = 4


#: 每个数据源的公开入口（报告里要能让人点回去复核）。
#: 放在这里而不是适配器里，是因为这些 URL 属于"展示元数据"，不该影响取数逻辑；
#: 新增适配器时同步补一行，`tests/test_entity.py` 会检查覆盖率。
SOURCE_HOMEPAGES: dict[str, str] = {
    "miit_icp": "https://beian.miit.gov.cn/",
    "vatsc": "https://tsm.miit.gov.cn/dxxzsp/",
    "vatsc_batch": "https://tsm.miit.gov.cn/dxxzsp/help/noticeDetail.jsp",
    "cac_filing": "https://beian.cac.gov.cn/",
    "mps_beian": "https://beian.mps.gov.cn/",
    "samr_food": "https://spaqjg.e-cqs.cn/spscxk/",
    "nmpa_device": "https://datasearch.nmpa.gov.cn/datasearch/home-index.html",
    "customs_credit": "https://credit.customs.gov.cn/",
    "mct_culture": "https://zwfw.mct.gov.cn/zwfw/wycx/whscjydw/",
    "nrta_radio_tv": "https://weihu.nrta.gov.cn/col/col35/index.html",
    "cq_credit": "https://nanchuan.xycq.gov.cn/",
    "patent": "http://epub.cnipa.gov.cn/",
}


@dataclass(slots=True)
class Resolution:
    kind: str
    value: str
    entity_name: str | None = None
    uscc: str | None = None
    via: str | None = None
    note: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "value": self.value,
            "entity_name": self.entity_name,
            "uscc": self.uscc,
            "via": self.via,
            "note": self.note,
        }


@dataclass(slots=True)
class Plan:
    """要把哪些「口径 × 渠道」打一遍。"""

    items: list[tuple[Institution, Channel, SourceSpec]] = field(default_factory=list)


def _applicable(adapter, kind: TargetKind) -> bool:
    """该源认不认这种输入。"""
    kinds = getattr(adapter, "target_kinds", ()) or ()
    if not kinds:
        return True
    return kind in kinds


# 口径级额外约束：同一个适配器承担多个口径时，个别口径只接受特定输入。
# 例：`miit_icp` 的 target_kinds 覆盖域名/企业名，但「违法违规查询」只认域名——
# 拿公司名去打它，上游会返回 blackListLevel=2（未列入），看起来像"查过了"，
# 实际这次查询在语义上是无效的。
_CHANNEL_REQUIRES: dict[str, TargetKind] = {
    "icp_black": TargetKind.DOMAIN,
}


def _available_plan(
    institutions: tuple[Institution, ...] | list[Institution],
    *,
    kind: TargetKind,
    include_manual: bool = False,
) -> tuple[Plan, list[dict[str, Any]]]:
    """挑出该打的「口径 × 渠道」。

    三道过滤，都是实测踩出来的：
    1. **按 target_kinds 过滤**：`cq_credit` 只认统一社会信用代码，拿公司名去打只会报
       `unavailable`；`icp_black` 只认域名。让它出一次错没有意义。
    2. **默认跳过 MANUAL_ONCE**：`vatsc` 要人工输 7 位码。聚合场景里它会把整体拖长，
       所以默认跳过并**明确告知**，
       需要时传 `include_manual=True`。
    3. **按 (source_id, params) 去重**：海关的两个口径共用同一个 source + 同一份 params，
       不打两次。
    """
    plan = Plan()
    skipped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for institution in institutions:
        for channel in institution.channels:
            source = channel.primary()
            if source is None:
                continue
            adapter = get_adapter(source.id)
            if adapter is None:
                continue
            if not _applicable(adapter, kind):
                skipped.append(
                    {
                        "institution": institution.short,
                        "channel": channel.label,
                        "source": source.id,
                        "reason": f"该源不接受「{kind}」类型的输入",
                    }
                )
                continue
            required = _CHANNEL_REQUIRES.get(channel.id)
            if required is not None and kind is not required:
                skipped.append(
                    {
                        "institution": institution.short,
                        "channel": channel.label,
                        "source": source.id,
                        "reason": f"该口径只接受「{required}」类型的输入",
                    }
                )
                continue
            manual = Capability.MANUAL_ONCE in (adapter.requires or ())
            if manual and not include_manual:
                skipped.append(
                    {
                        "institution": institution.short,
                        "channel": channel.label,
                        "source": source.id,
                        "reason": "需要人工（验证码/行为验证），默认不在聚合里跑；"
                        "可在机构速查页单独查，或传 include_manual=true",
                    }
                )
                continue
            key = (source.id, repr(sorted(dict(source.params).items())))
            if key in seen:
                continue
            seen.add(key)
            plan.items.append((institution, channel, source))
    return plan, skipped


async def resolve(value: str) -> Resolution:
    """把输入归一成「一个能用来查其余口径的主体」。"""
    text = (value or "").strip()
    if not text:
        raise ValueError("请输入公司名称、域名或统一社会信用代码")

    target = parse_target(text)
    if target.kind is TargetKind.DOMAIN:
        result = await quick_query("miit", "icp_web", target.value)
        records = result.get("records") or []
        if not records:
            reason = (result.get("error") or {}).get("message") if not result.get("ok") else None
            return Resolution(
                kind="domain",
                value=target.value,
                note=reason or "该域名没有查到 ICP 备案，无法由域名反推主办单位；请直接输入公司名称",
            )
        first = records[0]
        payload = first.get("payload") or {}
        name = payload.get("unitName") or first.get("scope")
        return Resolution(
            kind="domain",
            value=target.value,
            entity_name=str(name) if name else None,
            uscc=None,
            via="miit/icp_web",
            note="由 ICP 备案反推主办单位",
        )

    if target.kind is TargetKind.USCC:
        return Resolution(kind="uscc", value=target.value, uscc=target.value, via="input")

    return Resolution(
        kind=str(target.kind), value=target.value, entity_name=target.value, via="input"
    )


async def _one(
    institution: Institution,
    channel: Channel,
    source: SourceSpec,
    value: str,
    *,
    timeout: float,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "institution_id": institution.id,
        "institution": institution.short,
        "channel_id": channel.id,
        "channel": channel.label,
        "source_id": source.id,
        "source": source.label,
        "ok": False,
        "elapsed_ms": 0,
        "records_count": 0,
        "records": [],
        "error": None,
        # 覆盖边界跟着结论走：没有它，"应答但无记录"会被误读成"该主体没资质"。
        "caveats": list(getattr(get_adapter(source.id), "caveats", ()) or ()),
        # 证据链：至少给出「去哪儿复核」和「这条结论是怎么来的」。
        "source_url": SOURCE_HOMEPAGES.get(source.id),
    }
    try:
        result = await asyncio.wait_for(
            quick_query(
                institution.id, channel.id, value, mode="auto", source=source.id
            ),
            timeout=timeout,
        )
    except TimeoutError:
        base["error"] = {"kind": "timeout", "message": f"超过 {timeout:.0f}s 未返回"}
        return base
    except Exception as exc:  # noqa: BLE001
        log.warning("聚合查询 %s/%s 失败：%s", institution.id, channel.id, exc)
        base["error"] = {"kind": "adapter_error", "message": str(exc)}
        return base

    base["ok"] = bool(result.get("ok"))
    base["elapsed_ms"] = int(result.get("elapsed_ms") or 0)
    records = result.get("records") or []
    base["records"] = records
    base["records_count"] = len(records)
    base["cached"] = bool(result.get("cached"))
    if result.get("error"):
        base["error"] = result["error"]
    if result.get("hint") and not records:
        base["hint"] = result["hint"]
    return base


def _summary(channels: list[dict[str, Any]]) -> dict[str, Any]:
    by_category: dict[str, int] = {}
    valid = revoked = other = 0
    not_listed = 0
    fuzzy = 0
    by_basis: dict[str, int] = {}
    unverified_valid = 0
    total = 0
    for channel in channels:
        for record in channel.get("records") or []:
            status = str(record.get("status") or "unknown")
            if status == "not_listed":
                # 「已核查但未列入名单」是**否定性结论**，不是一条资质记录。
                # 把它算进总数会让用户以为查到了什么，所以单独计数。
                not_listed += 1
                continue
            total += 1
            category = str(record.get("category") or "unknown")
            by_category[category] = by_category.get(category, 0) + 1
            if record.get("related") is False:
                fuzzy += 1
            basis = str(record.get("status_basis") or "hit")
            by_basis[basis] = by_basis.get(basis, 0) + 1
            if status == "valid":
                if basis in ("source", "expiry"):
                    valid += 1
                else:
                    # 只是命中、没有有效性依据 —— 不能算进「有效」
                    unverified_valid += 1
                    other += 1
            elif status == "revoked":
                revoked += 1
            else:
                other += 1
    ok_channels = sum(1 for c in channels if c.get("ok"))
    return {
        "by_category": by_category,
        "total_records": total,
        "valid_count": valid,
        "revoked_count": revoked,
        "unknown_count": other,
        "not_listed_count": not_listed,
        "possibly_unrelated_count": fuzzy,
        "status_basis_counts": by_basis,
        "valid_by_basis": {"verified": valid, "unverified": unverified_valid},
        "channels_total": len(channels),
        "channels_ok": ok_channels,
        "conflicts": _find_conflicts(channels),
    }


def _find_conflicts(channels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一个证号在不同渠道给出不同状态 → 列出来让人核对。

    典型场景：发放名单（历史）显示已注销，而实时渠道仍能查到；或省级与部级记录并存。
    系统不替用户裁决谁对，但必须**指出矛盾**——这是尽调里最容易出事的地方。
    """
    seen: dict[str, list[dict[str, Any]]] = {}
    for channel in channels:
        for record in channel.get("records") or []:
            number = str(record.get("license_no_normalized") or record.get("license_no") or "")
            if not number:
                continue
            seen.setdefault(number, []).append(
                {
                    "status": str(record.get("status") or "unknown"),
                    "status_basis": str(record.get("status_basis") or "hit"),
                    "institution": channel.get("institution"),
                    "channel": channel.get("channel"),
                    "source": channel.get("source"),
                    "scope": record.get("scope"),
                }
            )

    conflicts: list[dict[str, Any]] = []
    for number, items in seen.items():
        statuses = {item["status"] for item in items}
        if len(statuses) > 1 and "not_listed" not in statuses:
            conflicts.append({"license_no": number, "statuses": sorted(statuses), "records": items})
    return conflicts


async def run_entity(
    value: str,
    *,
    format: str = "json",
    timeout: float = DEFAULT_TIMEOUT,
    concurrency: int = DEFAULT_CONCURRENCY,
    include_manual: bool = False,
    institutions: tuple[Institution, ...] | list[Institution] | None = None,
) -> dict[str, Any]:
    started = asyncio.get_event_loop().time()
    resolution = await resolve(value)

    query_value = resolution.entity_name or resolution.uscc or resolution.value
    kind = parse_target(query_value).kind
    plan, skipped = _available_plan(
        institutions if institutions is not None else INSTITUTIONS,
        kind=kind,
        include_manual=include_manual,
    )

    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def guarded(item):
        institution, channel, source = item
        async with semaphore:
            return await _one(institution, channel, source, query_value, timeout=timeout)

    results = await asyncio.gather(
        *(guarded(item) for item in plan.items), return_exceptions=True
    )
    channels: list[dict[str, Any]] = []
    for item, result in zip(plan.items, results, strict=False):
        if isinstance(result, BaseException):
            institution, channel, source = item
            channels.append(
                {
                    "institution_id": institution.id,
                    "institution": institution.short,
                    "channel_id": channel.id,
                    "channel": channel.label,
                    "source_id": source.id,
                    "ok": False,
                    "elapsed_ms": 0,
                    "records_count": 0,
                    "records": [],
                    "error": {"kind": "internal", "message": str(result)},
                }
            )
        else:
            channels.append(result)

    # 补充：域名入口时，用**原始域名**再打一次「违法违规查询」。
    # 主流程是用解析出的企业名去查的，而这个口径只认域名——不补这一下，
    # 域名用户就永远看不到「该域名是否被通报」。
    if resolution.kind == "domain" and resolution.entity_name:
        for institution in INSTITUTIONS if institutions is None else institutions:
            if institution.id != "miit":
                continue
            for channel in institution.channels:
                if channel.id != "icp_black":
                    continue
                source = channel.primary()
                if source is None:
                    continue
                channels.append(
                    await _one(
                        institution, channel, source, resolution.value, timeout=timeout
                    )
                )

    elapsed_ms = int((asyncio.get_event_loop().time() - started) * 1000)
    _mark_related(channels, query_value)
    payload = {
        "ok": True,
        "query": value,
        "resolved": resolution.as_dict(),
        "query_value": query_value,
        "channels": channels,
        "skipped": skipped,
        "summary": _summary(channels),
        "elapsed_ms": elapsed_ms,
        "generated_at": datetime.now(UTC).isoformat(),
    }
    # 留痕：一键全查此前完全不写历史，尽调场景没法复核「我当时查了什么、什么时候查的」。
    # 只存通道级摘要（不存整份 records），避免把库撑大；完整记录仍可从各源重查。
    try:
        import ujson as _ujson

        from qualiquery.core.config import config as _config
        from qualiquery.core.db import session_scope as _session_scope
        from qualiquery.core.jobs import new_id as _new_id
        from qualiquery.core.models import Observation as _Observation
        from qualiquery.core.models import QueryHistory as _QueryHistory
        from qualiquery.net.evidence import save_raw as _save_raw

        if getattr(_config.history, "save_query_history", True):
            async with _session_scope() as session:
                row = _QueryHistory(
                    type="entity",
                    keyword=value[:256],
                    result_count=int(payload["summary"].get("total_records") or 0),
                    payload={
                        "resolved": payload["resolved"],
                        "summary": payload["summary"],
                        "skipped": payload["skipped"],
                        "channels": [
                            {
                                "institution": c.get("institution"),
                                "channel": c.get("channel"),
                                "source": c.get("source"),
                                "ok": c.get("ok"),
                                "records_count": c.get("records_count"),
                                "error": c.get("error"),
                            }
                            for c in payload["channels"]
                        ],
                        "generated_at": payload["generated_at"],
                    },
                )
                session.add(row)
                await session.flush()
                payload["history_id"] = row.id

                # 证据链：每个有记录的口径落一条 Observation（原始 records 的 payload
                # gzip 到 evidence 目录 + sha256）。尽调底稿要求「任何人能照着复核」，
                # 只有摘要不够；但也不把整份 JSON 塞进数据库。
                observation_ids: dict[str, str] = {}
                for channel in payload["channels"]:
                    records = channel.get("records") or []
                    if not records:
                        continue
                    observation_id = _new_id("o")
                    raw = _ujson.dumps(
                        [record.get("payload") for record in records], ensure_ascii=False
                    ).encode()
                    ref = _save_raw(raw, prefix=str(channel.get("source_id") or "entity"))
                    session.add(
                        _Observation(
                            id=observation_id,
                            job_id=None,
                            source_id=str(channel.get("source_id") or ""),
                            adapter_version="entity",
                            request_digest=hashlib.sha256(
                                f"{value}|{channel.get('channel_id')}".encode()
                            ).hexdigest(),
                            http_status=200,
                            response_sha256=ref.sha256,
                            response_ref=ref.path,
                            response_bytes=ref.size,
                            summary={
                                "query": value,
                                "channel": channel.get("channel"),
                                "records": len(records),
                            },
                        )
                    )
                    observation_ids[str(channel.get("channel_id"))] = observation_id
                payload["observation_ids"] = observation_ids
    except Exception:  # noqa: BLE001 — 留痕失败不影响查询本身
        log.warning("一键全查写历史失败", exc_info=True)

    if format == "md":
        payload["markdown"] = to_markdown(payload)
    return payload


def _mark_related(channels: list[dict[str, Any]], query_value: str) -> None:
    """给每条记录标 `related`：名称里到底有没有出现你要查的主体。

    为什么需要：上游都是**模糊匹配**，查「腾讯」会把「北京华腾讯联网络科技」
    「四川中腾讯源信息科技」也带回来。小白会把整张表当成"腾讯系"交上去，
    所以必须逐条标出"这条到底是不是你要的那家"。
    """
    needle = normalize_name(query_value)
    if not needle:
        return
    for channel in channels:
        is_index = str(channel.get("source_id")) in {"vatsc_batch", "nrta_radio_tv", "customs_credit"}
        for record in channel.get("records") or []:
            payload = record.get("payload") or {}
            # scope 里是「主体 · 产品」；payload 里各源字段名不同（ICP 是 unitName，
            # 药监是 COUNTERPART，海关是 fullName…）。只拼 scope+entity_name 会把
            # 「主体明明写在 scope 里」的记录误判成非精确匹配。
            parts = [
                str(record.get("scope") or ""),
                str(payload.get("entity_name") or ""),
                str(payload.get("unitName") or ""),
                str(payload.get("COUNTERPART") or ""),
                str(payload.get("fullName") or ""),
                str(payload.get("subjectName") or ""),
                str(payload.get("producer") or ""),
                str(payload.get("company") or ""),
                str(payload.get("name") or ""),
                " ".join(str(x) for x in (payload.get("applicants") or []) if x),
            ]
            haystack = "|".join(parts)
            record["related"] = normalize_name(haystack).find(needle) >= 0
            record["match_kind"] = "exact_name" if record["related"] else "fuzzy"
            if is_index:
                record["match_kind"] = "index_snapshot"
def to_markdown(result: dict[str, Any]) -> str:
    """把聚合结果渲染成一份可直接贴进文档的 Markdown。"""
    resolved = result.get("resolved") or {}
    summary = result.get("summary") or {}
    name = resolved.get("entity_name") or resolved.get("value") or result.get("query")
    lines: list[str] = [
        f"# 资质全查：{name}",
        "",
        f"- 查询输入：`{result.get('query')}`",
        f"- 主体：{name}",
    ]
    if resolved.get("kind") == "domain":
        lines.append(f"- 由域名 **{resolved.get('value')}** 经 ICP 备案反推主办单位")
    if resolved.get("uscc"):
        lines.append(f"- 统一社会信用代码：`{resolved['uscc']}`")

    skipped = result.get("skipped") or []
    channels_total = summary.get("channels_total", 0) + len(skipped)
    basis = summary.get("valid_by_basis") or {}
    lines += [
        f"- 生成时间：{_local_time(result.get('generated_at'))}",
        f"- 汇总：共 {summary.get('total_records', 0)} 条记录，"
        f"有效 {summary.get('valid_count', 0)}（有依据 {basis.get('verified', 0)}、"
        f"仅命中无依据 {basis.get('unverified', 0)}）、已注销 {summary.get('revoked_count', 0)}；"
        f"已查口径 {summary.get('channels_ok', 0)}/{channels_total}"
        f"（另有 {len(skipped)} 项按设计未自动查询，见文末）",
    ]
    if summary.get("possibly_unrelated_count"):
        lines.append(
            f"- ⚠️ 其中 **{summary['possibly_unrelated_count']} 条**是模糊匹配带回来的"
            f"（主体名里并不含「{name}」），交出去前请逐条核对"
        )
    lines.append("")

    grouped: dict[str, list[dict[str, Any]]] = {}
    for channel in result.get("channels") or []:
        # 只有「未列入」这种否定性结论，不必单开一节
        if [r for r in (channel.get("records") or []) if str(r.get("status")) != "not_listed"]:
            grouped.setdefault(channel["institution"], []).append(channel)

    if not grouped:
        lines += ["> 没有查到任何资质记录。原因可能是该主体确实没有，也可能对应源站被拦截——见文末「未取到」。", ""]

    for institution, channels in grouped.items():
        lines += [f"## {institution}", ""]
        for channel in channels:
            visible = [r for r in channel["records"] if str(r.get("status")) != "not_listed"]
            lines += [f"### {channel['channel']}（{len(visible)} 条）", ""]
            observed = next(
                (r.get("observed_at") for r in visible if r.get("observed_at")), None
            )
            lines.append(
                f"> 来源：{_cell(channel.get('source'))}"
                + (f"（{channel.get('source_url')}）" if channel.get("source_url") else "")
                + "；"
                f"抓取时间：{_local_time(observed)}；"
                f"状态依据：{'源站字段' if any(r.get('status_basis') == 'source' for r in visible) else '有效期推算' if any(r.get('status_basis') == 'expiry' for r in visible) else '仅命中（未核验有效性）'}"
            )
            lines.append("")
            lines += [
                "| 编号 | 对象 / 主体 | 状态 | 起始 | 到期 | 备注 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for record in visible[:50]:
                payload = record.get("payload") or {}
                note = (
                    payload.get("item")
                    or payload.get("section")
                    or payload.get("patent_type")
                    or ""
                )
                if record.get("related") is False and note:
                    note = f"⚠️ 非精确匹配 · {note}"
                elif record.get("related") is False:
                    note = "⚠️ 非精确匹配"
                lines.append(
                    "| {no} | {scope} | {status} | {start} | {end} | {note} |".format(
                        no=_cell(record.get("license_no")),
                        scope=_cell(record.get("scope")),
                        status=_status_cn(record.get("status")),
                        start=_cell(record.get("issued_at")) or "—",
                        end=_cell(record.get("expires_at")) or "—",
                        note=_cell(note),
                    )
                )
            if len(visible) > 50:
                lines.append(f"| … | 另有 {len(visible) - 50} 条 |  |  |  |  |")
            lines.append("")

    # 「未取到」只列真正没拿到东西的口径；只有 not_listed 记录的口径属于
    # 「查过了、明确未列入」，放在正文里说明即可，不算未取到。
    missing = [
        c
        for c in result.get("channels") or []
        if not [r for r in (c.get("records") or []) if str(r.get("status")) != "not_listed"]
    ]
    if missing:
        lines += ["## 未取到", ""]
        for channel in missing:
            error = channel.get("error") or {}
            kind = error.get("kind") or "not_found"
            reason = error.get("message") or channel.get("hint") or "无记录"
            lines.append(f"- **{channel['institution']} · {channel['channel']}**（{kind}）：{reason}")
            caveats = channel.get("caveats") or []
            if kind in ("not_found", "") and caveats:
                # 「应答但无记录」必须带覆盖边界，否则会被当成「该主体没有这项资质」
                lines.append(f"  - 覆盖边界：{caveats[0]}")
        lines.append("")

    if skipped:
        lines += [
            "## 本次未查询（按设计跳过）",
            "",
            "> 这些口径**没有**自动查询，不代表「没有资质」，别把缺席当成结论。",
            "",
        ]
        for item in skipped:
            lines.append(
                f"- **{item.get('institution')} · {item.get('channel')}**：{item.get('reason')}"
            )
        lines.append("")

    conflicts = summary.get("conflicts") or []
    if conflicts:
        lines += [
            "## 跨渠道冲突（请人工核对）",
            "",
            "> 同一个证号在不同渠道给出了不同状态。系统不替你裁决，但必须让你看见。",
            "",
            "| 证号 | 状态 | 机构 · 口径 |",
            "| --- | --- | --- |",
        ]
        for conflict in conflicts[:20]:
            for item in conflict["records"]:
                lines.append(
                    f"| {_cell(conflict['license_no'])} | {_status_cn(item['status'])} "
                    f"| {_cell(item.get('institution'))} · {_cell(item.get('channel'))} |"
                )
        lines.append("")

    lines += [
        "> 数据来自各政府网站的公开发布内容，非官方接口；以源站为准，"
        "本报告不构成法律意见。"
        f"抓取时间 {_local_time(result.get('generated_at'))}。",
        "",
    ]
    return "\n".join(lines)


_STATUS_CN = {
    "valid": "有效",
    "expired": "已过期",
    "revoked": "已注销",
    "unknown": "未知",
    "not_listed": "未列入",
}


def _status_cn(status: Any) -> str:
    key = str(status or "unknown")
    return f"{_STATUS_CN.get(key, key)}（{key}）" if key in _STATUS_CN else key


def _local_time(value: Any) -> str:
    """把 UTC ISO 时间转成本机时区、可读格式。

    导出给领导看的文件里出现 `2026-12-21T14:58:27.923505+00:00` 是减分项。
    """
    if not value:
        return "—"
    try:
        moment = datetime.fromisoformat(str(value))
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        return moment.strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(value)


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "／").replace("\n", " ")
