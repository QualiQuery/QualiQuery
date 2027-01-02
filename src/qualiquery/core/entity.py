"""按输入与范围规划查询，每次返回同一份可复核的主体快照。"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from html import escape
from typing import Any

from qualiquery.adapters.base import Capability
from qualiquery.adapters.registry import get_adapter
from qualiquery.core.categories import all_categories, category_label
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
    # If resolution failed, the domain channel can reuse the same observation.
    icp_result: dict[str, Any] | None = field(default=None, repr=False)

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


def _channel_categories(channel: Channel, source: SourceSpec) -> set[str]:
    """A multi-category adapter can expose several independently searchable channels."""
    if channel.id in {"food_production", "customs_credit", "customs_declaration", "software_copyright"}:
        return {channel.id}
    bound = source.params.get("categories")
    if bound:
        return {bound} if isinstance(bound, str) else set(bound)
    return set(getattr(get_adapter(source.id), "categories", ()))


def _available_plan(
    institutions: tuple[Institution, ...] | list[Institution],
    *,
    kind: TargetKind,
    include_manual: bool = False,
    categories: set[str] | None = None,
    original_domain: bool = False,
) -> tuple[Plan, list[dict[str, Any]]]:
    """Select a compatible source before dispatch, preserving skips in the requested scope."""
    plan = Plan()
    skipped: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], int] = {}
    for institution in institutions:
        for channel in institution.channels:
            options = [
                s for s in channel.sources
                if not categories or categories.intersection(_channel_categories(channel, s))
            ]
            if not options:
                continue
            channel_kind = TargetKind.DOMAIN if original_domain and channel.id == "icp_black" else kind
            reason = "该口径尚未接入"
            required = _CHANNEL_REQUIRES.get(channel.id)
            for source in options:
                adapter = get_adapter(source.id)
                if adapter is None:
                    continue
                if required and channel_kind != required:
                    reason = f"该口径只接受「{required}」类型的输入"
                    continue
                if not _applicable(adapter, channel_kind):
                    reason = f"该源不接受「{channel_kind}」类型的输入"
                    continue
                if not include_manual and Capability.MANUAL_ONCE in (adapter.requires or ()):
                    reason = "需要人工确认，请前往机构速查页单独查询"
                    continue
                key = (source.id, repr(sorted(source.params.items())))
                if key not in seen:
                    seen[key] = len(plan.items)
                    plan.items.append((institution, channel, source))
                else:
                    # One index query can cover two channels. Name both in the report.
                    index = seen[key]
                    owner, existing, spec = plan.items[index]
                    merged = replace(existing, label=f"{existing.label} / {channel.label}")
                    plan.items[index] = (owner, merged, spec)
                break
            else:
                skipped.append({
                    "institution_id": institution.id, "institution": institution.short, "channel": channel.label,
                    "channel_id": channel.id, "source": options[0].id, "reason": reason,
                })
    return plan, skipped


def preview_plan(value: str, categories: list[str] | None = None, *, kind: str | None = None) -> dict[str, Any]:
    """Preview only. A domain's actual coverage depends on resolving its operator."""
    detected = parse_target(value, kind).kind
    domain = detected == TargetKind.DOMAIN
    plan, skipped = _available_plan(
        INSTITUTIONS, kind=TargetKind.ENTITY_NAME if domain else detected, original_domain=domain,
        categories=set(categories or ()),
    )
    return {
        "kind": str(detected), "planned": len(plan.items), "skipped": skipped, "requires_resolution": domain,
        "categories": {key: category_label(key) for key in all_categories()},
        "tasks": [
            {
                "institution": inst.short, "channel": channel.label, "source": source.label,
                "institution_id": inst.id, "channel_id": channel.id, "source_id": source.id,
            }
            for inst, channel, source in plan.items
        ],
    }


async def resolve(value: str, *, kind: str | None = None, mode: str = "auto") -> Resolution:
    target = parse_target(value, kind)
    if target.kind == TargetKind.DOMAIN:
        try:
            result = await quick_query("miit", "icp_web", target.value, kind="domain", mode=mode)
        except Exception as exc:
            log.warning("域名主办单位解析失败：%s", type(exc).__name__)
            result = {"ok": False, "error": {"kind": "adapter_error", "message": "无法读取 ICP 备案"}}
        records = result.get("records") or []
        names = {}
        for record in records:
            payload = record.get("payload") or {}
            if not isinstance(payload, dict):
                continue
            domain = payload.get("domain") or payload.get("domainName")
            if domain and parse_target(str(domain), TargetKind.DOMAIN).normalized != target.normalized:
                continue
            owner = str(payload.get("unitName") or "").strip()
            if owner:
                names[normalize_name(owner)] = owner
        if len(names) == 1 and result.get("ok") and not result.get("partial"):
            return Resolution("domain", target.value, entity_name=next(iter(names.values())),
                              via="miit/icp_web", note="由 ICP 备案反推主办单位")
        reason = "无法确认 ICP 主办单位"
        if len(names) > 1:
            reason = "该域名对应多个主办单位"
        elif result.get("partial"):
            reason = "备案结果不完整，无法唯一确认主办单位"
        return Resolution("domain", target.value, note=f"{reason}，请直接输入公司名称",
                          icp_result=result)
    if target.kind == TargetKind.USCC:
        return Resolution("uscc", target.value, uscc=target.normalized, via="input")
    return Resolution(str(target.kind), target.value, entity_name=target.value, via="input")


async def _one(
    institution: Institution,
    channel: Channel,
    source: SourceSpec,
    value: str,
    *,
    timeout: float,
    mode: str,
    kind: str,
    categories: set[str],
    observed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "institution_id": institution.id,
        "institution": institution.short,
        "channel_id": channel.id,
        "channel": channel.label,
        "source_id": source.id,
        "source": source.label,
        "ok": False,
        "outcome": "failed",
        "elapsed_ms": 0,
        "records_count": 0,
        "records": [],
        "error": None,
        # 覆盖边界跟着结论走：没有它，"应答但无记录"会被误读成"该主体没资质"。
        "caveats": list(getattr(get_adapter(source.id), "caveats", ()) or ()),
        # 证据链：至少给出「去哪儿复核」和「这条结论是怎么来的」。
        "source_url": SOURCE_HOMEPAGES.get(source.id),
    }
    if timeout <= 0 and observed is None:
        base["error"] = {"kind": "timeout", "message": "已达到总时间预算，该口径未执行"}
        return base
    try:
        result = observed if observed is not None else await asyncio.wait_for(
            quick_query(
                institution.id, channel.id, value, mode=mode, source=source.id, kind=kind,
                **({"index_categories": categories} if source.id == "customs_credit" else {}),
            ),
            timeout=timeout,
        )
    except TimeoutError:
        base["_budget_timeout"] = True
        base["error"] = {"kind": "timeout", "message": f"超过 {timeout:.2g}s 未返回"}
        return base
    except Exception as exc:  # noqa: BLE001
        log.warning("聚合查询 %s/%s 失败：%s", institution.id, channel.id, type(exc).__name__)
        base["error"] = {"kind": "adapter_error", "message": "渠道执行失败，请检查运行环境。"}
        return base

    base["ok"] = bool(result.get("ok"))
    base["elapsed_ms"] = int(result.get("elapsed_ms") or 0)
    records = result.get("records") or []
    if categories:
        records = [r for r in records if r.get("category") in categories]
    base["records"] = records
    base["records_count"] = len(records)
    base["cached"] = bool(result.get("cached"))
    if result.get("error"):
        base["error"] = result["error"]
    for key in ("hint", "pagination", "partial", "failed_paths", "cached_at", "stale_count", "adapter_version"):
        if key in result:
            base[key] = result[key]
    outcome = result.get("outcome")
    if base["ok"] and outcome != "index_empty":
        outcome = "hit" if records else "live_miss" if outcome != "snapshot_miss" else "snapshot_miss"
        if records and all(r.get("status") == "not_listed" for r in records):
            outcome = "not_listed"
    base["outcome"] = "partial" if base.get("partial") else outcome or "failed"
    return base


def _summary(channels: list[dict[str, Any]]) -> dict[str, Any]:
    by_category: dict[str, int] = {}
    valid = revoked = other = stale = 0
    not_listed = 0
    fuzzy = 0
    by_basis: dict[str, int] = {}
    unverified_valid = 0
    total = 0
    conflicts = _find_conflicts(channels)
    disputed = {(c["category"], c["license_no"]) for c in conflicts}
    for channel in channels:
        for record in channel.get("records") or []:
            status = str(record.get("status") or "unknown")
            if status == "not_listed":
                # 「已核查但未列入名单」是**否定性结论**，不是一条资质记录。
                # 把它算进总数会让用户以为查到了什么，所以单独计数。
                not_listed += 1
                continue
            total += 1
            stale += int(record.get("stale") is True)
            category = str(record.get("category") or "unknown")
            by_category[category] = by_category.get(category, 0) + 1
            if record.get("related") is False:
                fuzzy += 1
                continue
            basis = str(record.get("status_basis") or "hit")
            by_basis[basis] = by_basis.get(basis, 0) + 1
            number = str(record.get("license_no_normalized") or record.get("license_no") or "")
            if (category, number) in disputed:
                other += 1
                continue
            if status == "valid":
                if basis in ("source", "expiry"):
                    valid += 1
                else:
                    # 只是命中、没有有效性依据 —— 不能算进「有效」
                    unverified_valid += 1
                    other += 1
            elif status == "revoked" and basis == "source":
                revoked += 1
            else:
                other += 1
    ok_channels = sum(1 for c in channels if c.get("ok"))
    return {
        "by_category": by_category,
        "total_records": total,
        "stale_count": stale,
        "valid_count": valid,
        "revoked_count": revoked,
        "unknown_count": other,
        "not_listed_count": not_listed,
        "possibly_unrelated_count": fuzzy,
        "status_basis_counts": by_basis,
        "valid_by_basis": {"verified": valid, "unverified": unverified_valid},
        "channels_total": len(channels),
        "channels_ok": ok_channels,
        "channels_partial": sum(bool(c.get("partial")) for c in channels),
        "confirmed_records": total - fuzzy,
        "conflicts": conflicts,
    }


def _find_conflicts(channels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一个证号在不同渠道给出不同状态 → 列出来让人核对。

    典型场景：发放名单（历史）显示已注销，而实时渠道仍能查到；或省级与部级记录并存。
    系统不替用户裁决谁对，但必须**指出矛盾**——这是尽调里最容易出事的地方。
    """
    seen: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for channel in channels:
        for record in channel.get("records") or []:
            if record.get("related") is False:
                continue
            number = str(record.get("license_no_normalized") or record.get("license_no") or "")
            if not number or record.get("status") not in {"valid", "expired", "revoked"}:
                continue
            if record.get("status_basis") not in {"source", "expiry"}:
                continue
            category = str(record.get("category") or "unknown")
            seen.setdefault((category, number), []).append(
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
    for (category, number), items in seen.items():
        statuses = {item["status"] for item in items}
        if len(statuses) > 1:
            conflicts.append({"category": category, "license_no": number, "statuses": sorted(statuses), "records": items})
    return conflicts


async def run_entity(
    value: str,
    *,
    format: str = "json",
    timeout: float = DEFAULT_TIMEOUT,
    total_timeout: float = DEFAULT_TOTAL_TIMEOUT,
    concurrency: int = DEFAULT_CONCURRENCY,
    include_manual: bool = False,
    institutions: tuple[Institution, ...] | list[Institution] | None = None,
    kind: str | None = None,
    mode: str = "auto",
    categories: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve the subject, execute an explicitly scoped plan and freeze one result."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    deadline = started + total_timeout
    wanted = set(categories or ())
    try:
        resolution = await asyncio.wait_for(resolve(value, kind=kind, mode=mode), min(timeout, total_timeout))
    except TimeoutError:
        resolution = Resolution("domain", value, note="查询主办单位超时，请直接输入公司名称",
                                icp_result={"ok": False, "error": {"kind": "timeout", "message": "查询 ICP 备案超时"}})
    query_value = resolution.entity_name or resolution.uscc or resolution.value
    query_kind = TargetKind.ENTITY_NAME if resolution.via == "miit/icp_web" else TargetKind(resolution.kind)
    original_domain = resolution.kind == "domain" and bool(resolution.entity_name)
    plan, skipped = _available_plan(
        institutions if institutions is not None else INSTITUTIONS,
        kind=query_kind, include_manual=include_manual, categories=wanted, original_domain=original_domain,
    )
    semaphore = asyncio.Semaphore(max(1, concurrency))

    budget_exhausted = False

    async def guarded(item):
        nonlocal budget_exhausted
        institution, channel, source = item
        use_domain = original_domain and channel.id == "icp_black"
        async with semaphore:
            remaining = 0 if budget_exhausted else deadline - loop.time()
            result = await _one(
                institution, channel, source, resolution.value if use_domain else query_value,
                timeout=min(timeout, remaining), mode=mode,
                kind="domain" if use_domain else str(query_kind), categories=wanted,
                observed=resolution.icp_result if channel.id == "icp_web" and source.id == "miit_icp" else None,
            )
            # Windows timers may expire just before the clock ticks over. A timed-out
            # slot given all remaining time cannot grant that same budget to queued work.
            if result.pop("_budget_timeout", False) and remaining <= timeout:
                budget_exhausted = True
            return result

    channels = list(await asyncio.gather(*(guarded(item) for item in plan.items)))
    _mark_related(channels, query_value, kind=query_kind)
    payload = {
        "ok": True,
        "query": value,
        "resolved": resolution.as_dict(),
        "query_value": query_value,
        "channels": channels,
        "skipped": skipped,
        "summary": _summary(channels),
        "elapsed_ms": int((loop.time() - started) * 1000),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    if wanted:
        payload["filtered_categories"] = sorted(wanted)
    if format == "md":
        payload["markdown"] = to_markdown(payload)
    try:
        from qualiquery.core.entity_history import archive_entity

        await archive_entity(payload)
    except Exception:
        log.warning("一键全查写历史失败", exc_info=True)
        payload["history_error"] = "查询已完成，但本次快照未保存"
    return payload


_SUBJECT_FIELDS = ("entity_name", "unitName", "COUNTERPART", "fullName", "subjectName", "producer", "company", "company_name", "nameSaic")
_CREDIT_FIELDS = ("uscc", "socialCreditCode", "creditCode", "unifiedSocialCreditCode", "UNISCID", "统一社会信用代码")


def _mark_related(channels: list[dict[str, Any]], query_value: str, *, kind: TargetKind | None = None) -> None:
    """Only compare complete holder fields. Products, search terms and partial names are not identities."""
    target = parse_target(query_value, kind)
    needle = normalize_name(target.normalized).casefold()
    for channel in channels:
        for record in channel.get("records") or []:
            payload = record.get("payload")
            payload = payload if isinstance(payload, dict) else {}
            source = channel.get("source_id") or record.get("source_id")
            names = [payload[k] for k in _SUBJECT_FIELDS if payload.get(k)]
            applicants = payload.get("applicants")
            if isinstance(applicants, list):
                names.extend(applicants)
            if record.get("entity_name"):
                names.append(record["entity_name"])
            if source == "cac_filing" and record.get("subject_name"):
                names.append(record["subject_name"])
            # Several sources put only a domain, product or patent title in scope.
            if not names and source not in {"cac_filing", "mps_beian", "patent", "cq_credit"}:
                scope = str(record.get("scope") or "")
                if " · " not in scope and (source != "miit_icp" or not payload):
                    names.append(scope)
            codes = {str(data[k]).strip().upper() for data in (payload, record) for k in _CREDIT_FIELDS if data.get(k)}
            match = "unconfirmed"
            if target.kind == TargetKind.USCC:
                if codes == {target.normalized}:
                    match = "exact_uscc"
            elif target.kind == TargetKind.ENTITY_NAME:
                owners = {normalize_name(str(name)).casefold() for name in names if name}
                if owners == {needle} or (source == "patent" and needle in owners):
                    match = "exact_name"
            record["match_kind"] = match
            record["related"] = match != "unconfirmed"


def to_markdown(result: dict[str, Any]) -> str:
    """把聚合结果渲染成一份可直接贴进文档的 Markdown。"""
    resolved = result.get("resolved") or {}
    summary = result.get("summary") or {}
    name = _cell(resolved.get("entity_name") or resolved.get("value") or result.get("query"))
    lines: list[str] = [
        f"# {'指定范围资质报告' if result.get('filtered_categories') else '资质全查报告'}：{name}",
        "",
        f"- 查询输入：`{_cell(result.get('query'))}`",
        f"- 主体：{name}",
    ]
    if resolved.get("note"):
        lines.append(f"- 主体解析：{_cell(resolved['note'])}")
    if resolved.get("uscc"):
        lines.append(f"- 统一社会信用代码：`{resolved['uscc']}`")

    skipped = result.get("skipped") or []
    lines += [
        f"- 生成时间：{_local_time(result.get('generated_at'))}",
        f"- 记录共 {summary.get('total_records', 0)} 条，主体已确认 {summary.get('confirmed_records', 0)} 条，"
        f"其中已核验有效 {summary.get('valid_count', 0)} 条，已注销 {summary.get('revoked_count', 0)} 条",
        f"- 有返回 {summary.get('channels_ok', 0)}/{summary.get('channels_total', 0)} 个任务，"
        f"结果不完整 {summary.get('channels_partial', 0)} 个，跳过 {len(skipped)} 项",
    ]
    if summary.get("stale_count"):
        lines.append(f"- **{summary['stale_count']} 条本地快照超过刷新周期**，建议更新索引。资质有效性需另行核实。")
    if summary.get("possibly_unrelated_count"):
        lines.append(f"- **{summary['possibly_unrelated_count']} 条主体待核**，未计入该主体的有效或注销数量")
    if result.get("filtered_categories"):
        lines.append("- 查询范围：" + "、".join(category_label(key) for key in result["filtered_categories"]))
    lines.append("")

    grouped: dict[str, list[dict[str, Any]]] = {}
    for channel in result.get("channels") or []:
        # 只有「未列入」这种否定性结论，不必单开一节
        if [r for r in (channel.get("records") or []) if str(r.get("status")) != "not_listed"]:
            grouped.setdefault(channel["institution"], []).append(channel)

    omitted = sum(
        (c.get("records_omitted") or 0) + (c.get("records_truncated") or 0) for c in result.get("channels", [])
    )
    if omitted:
        lines += [f"> 本报告按显示设置省略 {omitted} 条记录的明细，汇总仍按全部返回记录统计。", ""]
    elif result.get("outcome") in {"all_failed", "no_applicable_channels"}:
        lines += ["> 本次未取得有效观测，不能据此判断主体没有资质。", ""]
    elif not grouped:
        lines += ["> 没有查到任何资质记录。请查看下方各口径的观测结果与覆盖范围，未命中不能证明没有资质。", ""]

    for institution, channels in grouped.items():
        lines += [f"## {institution}", ""]
        for channel in channels:
            visible = [r for r in channel["records"] if str(r.get("status")) != "not_listed"]
            lines += [f"### {channel['channel']}（{len(visible)} 条）", ""]
            lines.append(f"> 来源：{_cell(channel.get('source'))} {channel.get('source_url') or ''}")
            if any("stale" in row or row.get("snapshot_as_of") for row in visible):
                lines.append("> 观测时间为采集时间。名录截止日仅说明该名录覆盖到哪一天。")
            lines.append("")
            named = channel.get("source_id") == "cac_filing" and any(
                row.get("subject_name") or row.get("product_name") for row in visible
            )
            columns = ["登记主体", "算法 / 产品"] if named else ["对象 / 主体"]
            headers = ["编号", *columns, "状态", "依据", "观测时间", "起始", "到期", "备注"]
            lines += ["| " + " | ".join(headers) + " |", "| " + " --- |" * len(headers)]
            for record in visible:
                payload = record.get("payload")
                payload = payload if isinstance(payload, dict) else {}
                note = (
                    payload.get("item")
                    or payload.get("section")
                    or payload.get("patent_type")
                    or ""
                )
                scope = _cell(record.get("scope"))
                if named:
                    owner = _cell(record.get("subject_name"))
                    product = _cell(record.get("product_name"))
                    if not owner and not product and scope:
                        note = " · ".join(filter(None, (str(note), str(record["scope"]))))
                    scope = f"{owner or '—'} | {product or '—'}"
                if record.get("related") is False and note:
                    note = f"主体待核 · {note}"
                elif record.get("related") is False:
                    note = "主体待核"
                if record.get("snapshot_as_of"):
                    note = " · ".join(filter(None, (f"名录截止日 {record['snapshot_as_of']}", str(note))))
                if record.get("stale") is True:
                    note = " · ".join(filter(None, ("快照超过刷新周期", str(note))))
                lines.append(
                    "| {no} | {scope} | {status} | {basis} | {observed} | {start} | {end} | {note} |".format(
                        no=_cell(record.get("license_no")),
                        scope=scope,
                        status=("状态未知" if record.get("status") in {"valid", "revoked", "expired"}
                                and record.get("status_basis") not in {"source", "expiry"}
                                else _status_cn(record.get("status"))),
                        basis={"source": "源站字段", "expiry": "有效期推算"}.get(record.get("status_basis"), "仅命中"),
                        observed=_local_time(record.get("observed_at")),
                        start=_cell(record.get("issued_at")) or "—",
                        end=_cell(record.get("expires_at")) or "—",
                        note=_cell(note),
                    )
                )
            lines.append("")

    notes: dict[str, list[str]] = {}
    for channel in result.get("channels") or []:
        rows = channel.get("records") or []
        label = f"**{_cell(channel.get('institution'))} · {_cell(channel.get('channel'))}**"
        error = channel.get("error") or {}
        outcome = channel.get("outcome")
        details = []
        if channel.get("partial"):
            title = "结果不完整"
            page = channel.get("pagination") or {}
            if page:
                details.append(f"已取 {page.get('returned', len(rows))} 条，"
                               f"本次检索总数 {page['total'] if page.get('total') is not None else '未知'}")
                if page.get("inconsistent"):
                    details.append("分页信息冲突，完整性未知")
        elif outcome == "index_empty" or error.get("kind") == "index_empty":
            title = "未建立索引"
        elif not channel.get("ok") or error:
            title = "未取到"
        elif any(r.get("status") == "not_listed" for r in rows):
            title = "本次官方响应明确未列入"
            details.append("仅代表本次观测")
        elif not rows and (channel.get("records_omitted") or channel.get("records_truncated")):
            title = "已省略明细"
            details.append(f"返回 {channel['records_count']} 条")
        elif not rows:
            title = "本地快照未命中" if channel.get("cached") or outcome == "snapshot_miss" else "本次查询未命中"
        else:
            continue
        for text in (error.get("message"), channel.get("hint"), *(channel.get("caveats") or [])):
            if text and text not in details:
                details.append(_cell(text))
        notes.setdefault(title, []).append(f"- {label}" + (" · " + "，".join(details) if details else ""))
    for title, entries in notes.items():
        lines.extend([f"## {title}", "", *entries, ""])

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
        for conflict in conflicts:
            for item in conflict["records"]:
                lines.append(
                    f"| {_cell(conflict['license_no'])} | {_status_cn(item['status'])} "
                    f"| {_cell(item.get('institution'))} · {_cell(item.get('channel'))} |"
                )
        lines.append("")

    lines += [
        "> 数据来自各政府网站的公开发布内容，非官方接口；以源站为准，"
        "本报告不构成法律意见。"
        "各条记录的观测时间以表中所列为准。",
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
        return moment.strftime("%Y-%m-%d %H:%M %z").strip()
    except (TypeError, ValueError):
        return str(value)


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return escape(" ".join(text.splitlines()), quote=False).replace("|", "／").replace("`", "｀")
