"""Save a normalized, immutable report with its history row.

The raw adapter payloads stay in evidence storage under its own retention policy.
Deleting or pruning the history row also deletes the report. Older rows remain readable.
"""

from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import json
import zlib
from pathlib import Path
from typing import Any

from sqlalchemy import select

from qualiquery.adapters.registry import get_adapter
from qualiquery.core.config import config, store
from qualiquery.core.db import add_history, session_scope
from qualiquery.core.jobs import new_id
from qualiquery.core.models import Observation, QueryHistory
from qualiquery.core.timeutil import iso, observation_time
from qualiquery.net.evidence import load_raw, save_raw


def _encode_report(result: dict[str, Any]) -> str:
    from qualiquery.core.entity import to_markdown

    channels = []
    for channel in result["channels"]:
        records = [{k: v for k, v in r.items() if k != "payload"} for r in channel["records"]]
        channels.append({**channel, "records": records})
    report = {**result, "channels": channels, "markdown": result.get("markdown") or to_markdown(result)}
    raw = json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()
    return base64.b64encode(gzip.compress(raw, compresslevel=3)).decode("ascii")


def _prepare_archive(result: dict[str, Any]) -> tuple[dict[str, Any], list[Observation]]:
    observations = []
    observation_ids = {}
    summary_channels = []
    for channel in result["channels"]:
        summary_channels.append({key: channel.get(key) for key in (
            "institution", "channel", "source", "ok", "records_count", "error", "outcome", "partial", "stale_count",
        )})
        if not channel["records"]:
            continue
        source_id = channel["source_id"]
        adapter = get_adapter(source_id)
        fields = [r.get("payload") for r in channel["records"]]
        ref = save_raw(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode(), prefix=source_id)
        observation_id = new_id("o")
        observation_ids[channel["channel_id"]] = observation_id
        # 历史索引同一页可能包含不同时间的行，摘要保留逐条时间，不把归档时间当成抓取时间。
        times = [r.get("observed_at") or channel.get("cached_at") for r in channel["records"]]
        observed = [stamp for value in times if (stamp := observation_time(value))]
        observations.append(Observation(
            id=observation_id, job_id=None, source_id=source_id,
            observed_at=max(observed, default=observation_time(result.get("generated_at"))),
            adapter_version=str(channel.get("adapter_version") or getattr(adapter, "version", "unknown"))[:16],
            request_digest=hashlib.sha256(f"{result['query']}|{channel['channel_id']}".encode()).hexdigest(),
            http_status=0,  # No transport status is implied by an extracted record.
            response_sha256=ref.sha256, response_ref=ref.path, response_bytes=ref.size,
            summary={"query": result["query"], "channel": channel["channel"], "records": len(fields),
                     "cached": bool(channel.get("cached")), "cached_at": channel.get("cached_at"),
                     "record_observed_at": times,
                     "record_snapshot_as_of": [r.get("snapshot_as_of") for r in channel["records"]],
                     "record_stale": [r.get("stale") for r in channel["records"]],
                     "status_basis": [r.get("status_basis") or "hit" for r in channel["records"]],
                     "evidence_kind": "extracted_payloads"},
        ))
    meta = {k: result[k] for k in ("resolved", "summary", "skipped", "generated_at")}
    if result.get("filtered_categories"):
        meta["filtered_categories"] = result["filtered_categories"]
    meta.update(channels=summary_channels, has_snapshot=True, observation_ids=observation_ids)
    meta["_snapshot_v1"] = _encode_report({**result, "observation_ids": observation_ids})
    return meta, observations


async def archive_entity(result: dict[str, Any]) -> None:
    if not config.history.save_query_history or config.history.max_rows <= 0:
        return
    meta, observations = await asyncio.to_thread(_prepare_archive, result)
    async with session_scope() as session:
        history_id = await add_history(
            session, type_="entity", keyword=result["query"][:256],
            count=result["summary"]["total_records"], payload=meta,
        )
        if history_id is None:
            return
        session.add_all(observations)
    result.update(history_id=history_id, observation_ids=meta["observation_ids"])


async def read_snapshot(history_id: int) -> dict[str, Any] | None:
    async with session_scope() as session:
        row = await session.get(QueryHistory, history_id)
        if row is None or row.type != "entity" or not isinstance(row.payload, dict):
            return None
        encoded = row.payload.get("_snapshot_v1")
    if not encoded:
        return None
    try:
        report = await asyncio.to_thread(_decode_report, encoded)
    except (OSError, ValueError, TypeError, EOFError, zlib.error):
        return None
    return {**report, "history_id": history_id} if isinstance(report, dict) else None


def _decode_report(encoded: str) -> Any:
    return json.loads(gzip.decompress(base64.b64decode(encoded, validate=True)))


async def comparison_candidates(history_id: int, limit: int = 24) -> list[dict] | None:
    """Find matching reports before limiting, without loading every compressed snapshot."""
    history = QueryHistory
    meta = history.payload
    async with session_scope() as session:
        anchor = await session.get(history, history_id)
        if not anchor or anchor.type != "entity" or not isinstance(anchor.payload, dict):
            return None
        if not anchor.payload.get("_snapshot_v1"):
            return None
        scope = sorted(anchor.payload.get("filtered_categories") or [])
        subject = anchor.payload.get("resolved") or {}
        # The history keyword is capped at 256 chars. Compare full queries in
        # the rare case that two keywords may only share a prefix.
        full_query = None
        if len(anchor.keyword) == 256:
            try:
                full_query = (await asyncio.to_thread(_decode_report, anchor.payload["_snapshot_v1"]))["query"]
            except (KeyError, OSError, ValueError, TypeError, EOFError, zlib.error):
                return None
        query = select(
            history.id, history.created_at, history.result_count, meta["filtered_categories"], meta["resolved"],
        ).where(
            history.type == "entity", history.keyword == anchor.keyword,
            history.id != history_id, meta["has_snapshot"].as_boolean().is_(True),
        ).order_by(history.created_at.desc(), history.id.desc())
        candidates = []
        rows = await session.stream(query.execution_options(yield_per=32))
        try:
            async for row_id, created, count, categories, resolved in rows:
                if sorted(categories or []) != scope or not isinstance(resolved, dict):
                    continue
                if any(subject.get(k) != resolved.get(k) for k in ("kind", "entity_name", "uscc", "value")):
                    continue
                if full_query is not None:
                    row = await session.get(history, row_id)
                    try:
                        saved = await asyncio.to_thread(_decode_report, row.payload["_snapshot_v1"])
                        if saved["query"] != full_query:
                            continue
                    except (KeyError, OSError, ValueError, TypeError, EOFError, zlib.error):
                        continue
                candidates.append({"id": row_id, "created_at": iso(created), "result_count": count})
                if len(candidates) >= limit:
                    break
        finally:
            await rows.close()
        return candidates


def _read_extracted_fields(obs: Observation, index: int) -> dict[str, Any] | None:
    """Read just the requested row from the channel's archived field list."""
    if not obs.response_ref:
        return None
    try:
        path = Path(obs.response_ref).resolve()
        if not path.is_relative_to((store.data_dir / "evidence").resolve()):
            return None
        raw = load_raw(str(path))
        if hashlib.sha256(raw).hexdigest() != obs.response_sha256:
            return None
        fields = json.loads(raw)
    except (OSError, ValueError, EOFError, zlib.error):
        return None
    if not isinstance(fields, list) or not 0 <= index < len(fields) or not isinstance(fields[index], dict):
        return None
    return {"payload": fields[index], "observation_id": obs.id, "channel_sha256": obs.response_sha256}


async def read_evidence(history_id: int, channel_id: str, index: int) -> dict[str, Any] | None:
    async with session_scope() as session:
        row = await session.get(QueryHistory, history_id)
        if row is None or row.type != "entity" or not isinstance(row.payload, dict):
            return None
        obs_id = (row.payload.get("observation_ids") or {}).get(channel_id)
        if not obs_id or not row.payload.get("has_snapshot"):
            return None
        obs = await session.get(Observation, obs_id)
        if obs is None:
            return None
    return await asyncio.to_thread(_read_extracted_fields, obs, index)
