"""序列化：API 层与 MCP 工具共用，避免两边各写一份字段映射。"""

from __future__ import annotations

from typing import Any

from qualiquery.core.categories import all_categories, category_label
from qualiquery.core.normalize import TargetKind, parse_target
from qualiquery.core.timeutil import iso


def record_names(source_id: str | None, category: str | None, payload: Any) -> dict[str, str]:
    """只按来源明示的字段提取名称。旧缓存可缺少 _path，不能按分隔符反推 scope。"""
    if source_id != "cac_filing" or not isinstance(payload, dict):
        return {}
    from qualiquery.adapters.cac_filing import PATHS

    path = payload.get("_path")
    fields = {
        (product, subject) for route, (kind, product, subject) in PATHS.items()
        if (path is None or path == route) and (category is None or category == kind)
    }
    if len(fields) != 1:
        return {}
    product, subject = fields.pop()
    names = {}
    for key, field in (("subject_name", subject), ("product_name", product)):
        value = payload.get(field)
        if isinstance(value, str) and value.strip():
            names[key] = value.strip()
    return names


def record_to_dict(record: Any) -> dict[str, Any]:
    basis = getattr(record, "status_basis", None) or "hit"
    return {
        "id": record.id,
        "category": record.category,
        "license_no": record.license_no_raw,
        "license_no_normalized": record.license_no_normalized,
        "scope": record.scope,
        **record_names(record.source_id, record.category, record.payload),
        # 旧版数据库中只保留了状态，缺少支撑“有效”的依据，保留原行并保守展示。
        "status": "unknown" if record.status == "valid" and basis == "hit" else record.status,
        "status_basis": basis,
        "issued_at": record.issued_at,
        "expires_at": record.expires_at,
        "authority": record.authority,
        "source_id": record.source_id,
        "observation_id": getattr(record, "observation_id", None),
        "observed_at": iso(record.observed_at),
        "confidence": record.confidence,
        "cached": record.cached,
        "payload": record.payload,
    }


def job_to_dict(job: Any) -> dict[str, Any]:
    return {
        "id": job.id,
        "target": job.target,
        "sources": job.sources,
        "mode": job.mode,
        "state": job.state,
        "per_source": job.per_source or {},
        "count": job.count,
        "error": job.error,
        "created_at": iso(job.created_at),
        "finished_at": iso(job.finished_at),
    }


def entity_to_dict(key: str, records: list[Any]) -> dict[str, Any]:
    names: list[str] = []
    for record in records:
        payload = record.payload or {}
        if isinstance(payload, dict):
            name = payload.get("unitName") or payload.get("subjectName")
            if name and name not in names:
                names.append(str(name))
    present = {r.category for r in records}
    return {
        "entity": {"key": key, "names": names, "uscc": key if key and parse_target(key).kind is TargetKind.USCC else None},
        "records": [record_to_dict(r) for r in records],
        "sources_hit": sorted({r.source_id for r in records}),
        "missing_categories": [c for c in all_categories() if c not in present],
        "category_labels": {c: category_label(c) for c in all_categories()},
    }
