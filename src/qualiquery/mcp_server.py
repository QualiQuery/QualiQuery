"""MCP server（stdio / streamable-http）——AI 客户端的首选接入方式。

三条硬约束：

1. **与 HTTP API 共用实现**：``quali_query`` / ``quali_batch`` 直接调 ``core.service``，
   ``quali_entity`` 转发到 ``/api/entity``（一键全查的 owner 是 API 层，这里不复制一份）。
2. **结构化输出**：所有工具都只返回 JSON 字符串，字段稳定并带 ``schema_version``；
   失败也走同一层信封（``ok=false`` + ``error.kind``），调用方永远不需要解析异常文本。
3. **stdio 只走协议帧**：stdout 一旦被日志污染，客户端会直接判定握手失败。
   任何提示、日志、诊断一律写 stderr（见 ``_stdout_guard``）。

注意：当前环境装的是 mcp 2.x，入口类是 ``MCPServer``（v1 的 ``FastMCP`` 已改名）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from contextlib import contextmanager
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from qualiquery import __version__
from qualiquery.adapters.registry import all_sources
from qualiquery.core.categories import all_categories, category_label
from qualiquery.core.config import config
from qualiquery.core.db import init_db
from qualiquery.core.institutions import find_channel, list_institutions
from qualiquery.core.service import quick_query

log = logging.getLogger("qualiquery.mcp")

# 全部工具都是只读查询：不写源站、不改本地数据（历史留痕由后端负责）。
_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

#: 输出信封的版本号。字段增删都要动它，调用方据此判断兼容性。
SCHEMA_VERSION = 1

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", ""}
_ENTITY_PATH = "/api/entity"
_ENTITY_TIMEOUT_DEFAULT_MS = 60_000
_ENTITY_TIMEOUT_MIN_MS = 1_000
_ENTITY_TIMEOUT_MAX_MS = 180_000

_MAX_BATCH_VALUES = 50
_MAX_BATCH_TARGETS = 8
_MAX_CELL_RECORDS = 200

_QUERY_ERROR_HINTS = {
    "bad_request": "输入与口径不匹配：网站/APP 备案填域名或名称，许可填证号或统一社会信用代码。",
    "not_available": "口径不存在，或该口径还没有可用数据源。先调 quali_institutions 查 institution_id / channel_id。",
    "captcha_required": (
        "该口径需要真人看图输入验证码，MCP 工具无法代替：请在 Web 界面（/quick）完成这次查询，"
        "或先改用免验证码的替代渠道（如 miit/vatsc_batch 发放名单）。"
    ),
    "blocked": "源站反爬拦截（WAF / IP 信誉 / 频控）。稍后重试，或用 source 参数换同口径的另一个渠道。",
    "unavailable": "源站暂时不可用，或需要额外条件（浏览器通道 / 人工过码）。可稍后重试或换渠道。",
    "parse_error": "源站返回结构与适配器预期不符（站点改版）。请报告这个问题，不要读成「没有这个证」。",
    "adapter_error": "适配器内部错误。请报告这个问题；它不代表上游没有数据。",
}

server = MCPServer(
    "qualiquery",
    title="QualiQuery",
    description="国内资质证照查询聚合：ICP 备案、公安备案、算法与生成式 AI 备案、各类许可",
    version=__version__,
    instructions=(
        "QualiQuery 把国内十来个政府系统的公开查询入口聚合成一层。工具分工："
        "quali_institutions / quali_sources 查「有哪些口径」（查具体主体之前先看这两个）；"
        "quali_query 查一条；quali_batch 批量核对多个主体 × 指定口径；"
        "quali_entity 按输入与所选类别聚合，只有 related=true 且有状态依据才计入主体有效数。"
        "所有工具都返回 JSON 字符串。ok=false 时读 error.kind：bad_request（输入不合口径）、"
        "not_available（口径未接入）、captcha_required（需人工过码，工具无法代替）、"
        "blocked/unavailable/parse_error（源站侧问题）、service_unavailable（本地服务没起）。"
        "空结果只等于「本次未命中」，不等于「没有这个证」；不要代用户下法律结论。"
    ),
)


# --------------------------------------------------------------------------- 输出信封


def _dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def _envelope(tool: str, ok: bool, **fields: Any) -> str:
    return _dumps({"schema_version": SCHEMA_VERSION, "tool": tool, "ok": ok, **fields})


def _fail(tool: str, kind: str, message: str, *, hint: str | None = None, **fields: Any) -> str:
    error: dict[str, Any] = {"kind": kind, "message": message}
    if hint:
        error["hint"] = hint
    return _envelope(tool, False, error=error, **fields)


# --------------------------------------------------------------------------- 本地 API 转发


def api_base() -> str:
    """本地 HTTP 服务的基地址：环境变量优先，其次 config.system。"""
    raw = (os.environ.get("QUALIQUERY_API_URL") or "").strip()
    if raw:
        return raw.rstrip("/")
    host = config.system.host
    if host in _LOOPBACK_HOSTS:
        host = "127.0.0.1"
    return f"http://{host}:{config.system.port}"


class _ApiError(Exception):
    """转发失败的结构化载体：kind 直接进 ``error.kind``。"""

    def __init__(
        self,
        kind: str,
        message: str,
        *,
        hint: str | None = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.hint = hint
        self.http_status = http_status

    def as_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"kind": self.kind, "message": self.message}
        if self.hint:
            error["hint"] = self.hint
        if self.http_status is not None:
            error["http_status"] = self.http_status
        return error


_ENTITY_ERROR_HINTS = {
    "bad_request": "检查 value（1..200 字符、非空）与 categories（必须是 quali_institutions 里的类别 id）。",
    "not_found": "域名解析不出 ICP 主办单位时无法确定主体；改用公司全名或统一社会信用代码再试。",
    "timeout": "整次聚合超时：调大 timeout_ms（最大 180000）或把 categories 收窄到少数几个口径。",
    "internal": "服务端内部错误，请看 qualiquery serve 的控制台日志。",
}


async def _post_entity(body: dict[str, Any], *, timeout_s: float) -> dict[str, Any]:
    """POST /api/entity；把所有失败翻译成稳定的 ``error.kind``，绝不向上抛裸异常。"""
    base = api_base()
    url = f"{base}{_ENTITY_PATH}"
    headers = {"Accept": "application/json, text/markdown"}
    token = (os.environ.get("QUALIQUERY_API_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            response = await client.post(url, json=body, headers=headers)
    except httpx.ConnectError as exc:
        raise _ApiError(
            "service_unavailable",
            f"连不上 QualiQuery 服务 {base}：{exc}",
            hint=(
                "quali_entity 需要本地 HTTP 服务：先运行 `qualiquery serve`（默认 http://127.0.0.1:8000），"
                "或用环境变量 QUALIQUERY_API_URL 指向已运行的服务；完全不想起服务就用 quali_batch。"
            ),
        ) from exc
    except httpx.TimeoutException as exc:
        raise _ApiError(
            "timeout",
            f"{url} 在 {timeout_s:.0f}s 内没有响应：{exc}",
            hint="调大 timeout_ms（最大 180000），或把 categories 收窄到少数几个口径。",
        ) from exc
    except httpx.HTTPError as exc:
        raise _ApiError(
            "transport_error",
            f"请求 {url} 失败：{exc}",
            hint="检查 QUALIQUERY_API_URL 是否为可达的 HTTP 地址（含协议与端口），以及是否需要代理。",
        ) from exc
    return _interpret_entity_response(response, url=url)


def _interpret_entity_response(response: httpx.Response, *, url: str) -> dict[str, Any]:
    status = response.status_code
    content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()

    if status == 404:
        raise _ApiError(
            "endpoint_missing",
            f"{url} 返回 404：当前服务没有 /api/entity 端点。",
            hint=(
                "升级到含 /api/entity 的版本；若服务部署在别处，检查 QUALIQUERY_API_URL 是否指到了 "
                "QualiQuery 本体。在此期间可用 quali_batch 逐个口径查。"
            ),
            http_status=status,
        )
    if status in (401, 403):
        raise _ApiError(
            "unauthorized",
            f"{url} 返回 {status}：服务启用了认证，但请求没带有效凭据。",
            hint="设置环境变量 QUALIQUERY_API_TOKEN=<登录后拿到的会话 token>。",
            http_status=status,
        )

    if content_type.startswith("text/") and "json" not in content_type:
        text = response.text.strip()
        if status >= 400:
            raise _ApiError("http_error", f"{url} 返回 {status}：{text[:200]}", http_status=status)
        return {"ok": True, "format": "markdown", "markdown": text}

    try:
        data = response.json()
    except ValueError as exc:
        raise _ApiError(
            "bad_response",
            f"{url} 返回的不是 JSON（HTTP {status}，content-type={content_type or '空'}）：{response.text[:200]}",
            hint="确认 QUALIQUERY_API_URL 指向 QualiQuery 本体，而不是某个代理、网关或前端页面。",
            http_status=status,
        ) from exc

    if not isinstance(data, dict):
        raise _ApiError("bad_response", f"{url} 返回的 JSON 不是对象", http_status=status)

    if status >= 400:
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        kind = str(error.get("kind") or "http_error")
        message = str(error.get("message") or f"HTTP {status}")
        raise _ApiError(
            kind, message, hint=_ENTITY_ERROR_HINTS.get(kind), http_status=status
        )

    data.setdefault("ok", True)
    return data


@server.tool(
    name="quali_entity",
    annotations=_READ_ONLY,
    description=(
        "按公司名、域名或统一社会信用代码查询。categories 可指定 quali_institutions 返回的类别 ID，省略时查询所有适用口径。"
        "输入域名时会先查询 ICP 主办单位。"
        "本地索引的 snapshot_as_of 是名录截止日，observed_at 是采集时间。stale 只表示快照超过刷新周期。"
        "返回一份资质档案：每个口径的命中记录、按类别的有效/失效汇总、以及本次没查到的类别。"
        "\n能答：这家主体有哪些证、每个结论来自哪个源、哪些类别本次没命中。"
        "\n无需本地 HTTP 服务：工具直接在当前进程里跑聚合。"
        "\n答不了：需要人工看图过码的口径会被跳过（skipped 里说明原因），工具不会替你在图上输入验证码；"
        "「本次未命中」不等于「没有这个证」，更不是法律结论。"
        "\nformat=json 返回结构化档案，format=md 返回可直接贴给用户的 Markdown 报告。"
    ),
)
async def quali_entity(
    value: str,
    kind: str | None = None,
    categories: list[str] | None = None,
    timeout_ms: int = _ENTITY_TIMEOUT_DEFAULT_MS,
    mode: str = "auto",
    format: str = "json",
    include_records: bool = True,
    max_records_per_channel: int = 20,
) -> str:
    value = (value or "").strip()
    if not value:
        return _fail("quali_entity", "bad_request", "value 不能为空", hint="传公司名、域名或统一社会信用代码。")
    if len(value) > 200:
        return _fail(
            "quali_entity", "bad_request", f"value 有 {len(value)} 个字符，超过 200 的上限",
            hint="只传主体本身，不要把整段地址或备注带进来。",
        )
    if kind not in (None, "", "domain", "entity_name", "uscc"):
        return _fail(
            "quali_entity", "bad_request", f"kind={kind!r} 不是合法取值",
            hint="kind 只能是 domain / entity_name / uscc，或留空自动判别。",
        )
    if mode not in ("auto", "force_refresh"):
        return _fail(
            "quali_entity", "bad_request", f"mode={mode!r} 不是合法取值",
            hint="mode 只能是 auto（默认）或 force_refresh（实时源跳过缓存，本地索引不自动更新）。",
        )
    fmt = (format or "json").strip().lower()
    if fmt == "markdown":
        fmt = "md"
    if fmt not in ("json", "md"):
        return _fail("quali_entity", "bad_request", f"format={format!r} 不是合法取值", hint="format 只能是 json 或 md。")

    known = set(all_categories())
    wanted = [str(item).strip() for item in (categories or []) if str(item).strip()]
    if categories is not None and (not wanted or len(wanted) != len(categories)):
        return _fail("quali_entity", "bad_request", "指定类别不能为空。需要查询全部适用口径时请省略 categories。")
    unknown = [item for item in wanted if item not in known]
    if unknown:
        return _fail(
            "quali_entity", "bad_request", f"未知的资质类别：{', '.join(unknown)}",
            hint=f"可用类别：{', '.join(sorted(known))}",
        )

    timeout_ms = max(_ENTITY_TIMEOUT_MIN_MS, min(int(timeout_ms or _ENTITY_TIMEOUT_DEFAULT_MS), _ENTITY_TIMEOUT_MAX_MS))

    # 直接调用聚合实现，而不是转发 HTTP。
    # 理由：MCP server 通常由客户端（Claude Desktop / Cursor）以 stdio 拉起，
    # 这个进程里**没有** QualiQuery 的 HTTP 服务在跑；走 HTTP 会让主入口在默认场景下
    # 直接报 service_unavailable。HTTP 转发只在"MCP 在另一台机器上、指向远端服务"时才需要。
    try:
        from qualiquery.core.entity import run_entity

        data = await run_entity(
            value, format=fmt, timeout=timeout_ms / 1000, total_timeout=timeout_ms / 1000,
            kind=kind or None, mode=mode, categories=wanted,
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("quali_entity 聚合失败")
        return _fail(
            "quali_entity",
            "internal",
            str(exc),
            hint="这是本进程内的聚合异常，不是源站问题；可先跑 quali_sources 确认源已注册。",
        )

    max_records_per_channel = max(0, min(max_records_per_channel, _MAX_CELL_RECORDS))

    # 给模型的体积控制：上游记录里最占地方的是 `payload`（原始响应的一半以上）。
    # 模型要的是"有没有、什么号、什么状态、什么时候"，不是整段政府 JSON。
    # 实测：不裁时一份腾讯结果 90KB ≈ 3 万 token，会直接挤爆上下文。
    channels = []
    dropped_payload = 0
    _KEEP = (
        "category",
        "license_no",
        "scope",
        "status",
        "issued_at",
        "expires_at",
        "authority",
        "source_id",
        "cached",
        # 下面这些是让模型**正确解释**结论的依据，不能随 payload 一起剥掉：
        # status_basis（source/expiry/hit）、related/match_kind（是否同一主体）、observed_at（观测时间）。
        "status_basis",
        "related",
        "match_kind",
        "observed_at",
        "snapshot_as_of",
        "stale",
        "confidence",
    )
    for channel in data.get("channels") or []:
        records = []
        for record in (channel.get("records") or [])[: max_records_per_channel]:
            if isinstance(record, dict):
                if "payload" in record:
                    dropped_payload += 1
                records.append(
                    {k: record[k] for k in _KEEP if k in record and record[k] is not None}
                )
        entry = _annotate_query(dict(channel))
        entry["records"] = records if include_records else []
        if not include_records:
            entry["records_omitted"] = channel.get("records_count")
        elif channel.get("records_count", 0) > len(records):
            entry["records_truncated"] = channel.get("records_count", 0) - len(records)
        channels.append(entry)
    data["channels"] = channels
    data["truncated"] = {
        "payload_removed_records": dropped_payload,
        "max_records_per_channel": max_records_per_channel,
        "note": "payload 已剥离；需要原始字段请用 HTTP /api/entity 或机构速查页",
    }

    log.info("quali_entity value=%s format=%s channels=%s", value, fmt, len(data.get("channels") or []))
    # run_entity 自己也带一个 ok 字段，会和信封的 ok 撞车
    data.pop("ok", None)
    return _envelope("quali_entity", True, **data)


# --------------------------------------------------------------------------- 元数据工具


@server.tool(
    name="quali_sources",
    annotations=_READ_ONLY,
    description=(
        "【元数据】列出 QualiQuery 已注册的数据源（适配器）：通道类型（index 本地索引 / lookup 实时查询）、"
        "覆盖的资质类别、可接受的输入类型、验证码形态、缓存天数与已知限制。"
        "\n能答：这个项目到底覆盖了哪些官方渠道、哪些需要人工过码、哪些只是历史快照。"
        "\n答不了：任何具体主体的资质——那是 quali_query / quali_batch / quali_entity 的事。"
    ),
)
async def quali_sources() -> str:
    items: list[dict[str, Any]] = []
    for adapter in all_sources():
        desc = adapter.descriptor().as_dict()
        desc["adapter_version"] = getattr(adapter, "version", "1")
        desc["auto_note"] = getattr(adapter, "auto_note", None)
        items.append(desc)
    return _envelope("quali_sources", True, version=__version__, count=len(items), items=items)


@server.tool(
    name="quali_institutions",
    annotations=_READ_ONLY,
    description=(
        "【元数据】按「部门 → 查询口径 → 数据源渠道」三层列出可查询项，含未接入的占位项（available=false）。"
        "\n能答：某个部门有哪些口径、每个口径的 id 是什么、用什么输入（placeholder）、走哪些渠道、"
        "哪些渠道免验证码、有哪些已知限制（caveats）。"
        "\n答不了：具体主体的资质记录。调用 quali_query / quali_batch 前先用它确认 institution/channel。"
    ),
)
async def quali_institutions() -> str:
    items = list_institutions()
    return _envelope("quali_institutions", True, count=len(items), items=items,
                     categories={key: category_label(key) for key in all_categories()})


# --------------------------------------------------------------------------- 查询工具


def _annotate_query(result: dict[str, Any]) -> dict[str, Any]:
    """给 core.service 的错误补一条可执行 hint；顺手避免把验证码大图塞进上下文。"""
    error = result.get("error")
    if not isinstance(error, dict):
        return result
    kind = str(error.get("kind") or "")
    if kind == "captcha_required":
        extra = error.get("extra")
        if isinstance(extra, dict):
            image = extra.pop("image", None)
            if image is not None:
                extra["image_omitted"] = True
                extra["image_bytes"] = len(str(image))
    hint = _QUERY_ERROR_HINTS.get(kind)
    if hint:
        error["hint"] = hint
    return result


@server.tool(
    name="quali_query",
    annotations=_READ_ONLY,
    description=(
        "【单条查询】按「机构 + 口径」查一个主体的一条资质信息，同步返回结构化记录。"
        "\n能答：某域名 / 单位名称 / APP 名称 / 许可证号在一个口径下的备案或许可记录"
        "（证号、状态、有效期、发证机关、观测时间、是否命中缓存）以及是否未命中。"
        "\n答不了：一次查多个口径（用 quali_batch 或 quali_entity）；需要真人看图过码的口径"
        "（如 miit/vatsc 增值电信实时查询）会返回 error.kind=captcha_required；任何未公开信息都不返回。"
        "\n合法取值先调 quali_institutions。空结果只代表「本次未命中」。"
    ),
)
async def quali_query(
    value: str,
    institution: str = "miit",
    channel: str = "icp_web",
    kind: str | None = None,
    mode: str = "auto",
    source: str | None = None,
    timeout_ms: int = 60_000,
) -> str:
    value = (value or "").strip()
    if not value:
        return _fail(
            "quali_query", "bad_request", "value 不能为空",
            hint="网站备案填域名（如 baidu.com），许可填证号或统一社会信用代码。",
        )
    if mode not in ("auto", "force_refresh"):
        return _fail(
            "quali_query", "bad_request", f"mode={mode!r} 不是合法取值",
            hint="mode 只能是 auto（默认，走缓存）或 force_refresh（跳过缓存重查）。",
        )
    # 单口径也有慢源（药监局起浏览器 8–20s）。给模型一个总预算，免得一次调用
    # 把整个会话卡死；超时返回结构化 error 而不是让客户端等到断连。
    budget = max(1.0, min(float(timeout_ms or 60_000), 180_000.0) / 1000)
    try:
        result = await asyncio.wait_for(
            quick_query(institution, channel, value, kind=kind, mode=mode, source=source),
            timeout=budget,
        )
    except TimeoutError:
        return _fail(
            "quali_query",
            "timeout",
            f"超过 {budget:.0f}s 未返回",
            hint="该口径较慢（如需浏览器的药监局/海关）。可调大 timeout_ms（最大 180000），或先用 quali_entity 看哪些口径快。",
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("quali_query 失败 institution=%s channel=%s", institution, channel)
        return _fail(
            "quali_query", "internal", f"{type(exc).__name__}: {exc}",
            hint="这是 QualiQuery 自身的异常，不是上游查无此证。请看 MCP 进程的 stderr 日志。",
        )
    result = _annotate_query(result)
    return _dumps({"schema_version": SCHEMA_VERSION, "tool": "quali_query", **result})


def _parse_target_specs(targets: list[str] | None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """把 ``miit/icp_web`` 这类口径写法解析成可执行的 (institution, channel)。"""
    requested = [str(item).strip() for item in (targets or []) if str(item).strip()]
    if targets is None:
        requested = ["miit/icp_web"]
    valid: list[dict[str, Any]] = []
    invalid: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in requested:
        normalized = raw.replace("：", ":").replace(":", "/").replace("|", "/").strip()
        if "/" not in normalized:
            invalid.append({"target": raw, "reason": "格式应为 institution/channel，例如 miit/icp_web"})
            continue
        institution_id, channel_id = (part.strip() for part in normalized.split("/", 1))
        found = find_channel(institution_id, channel_id)
        if found is None:
            invalid.append(
                {"target": raw, "reason": f"没有 {institution_id}/{channel_id} 这个口径（用 quali_institutions 查）"}
            )
            continue
        institution, channel = found
        key = f"{institution.id}/{channel.id}"
        if key in seen:
            continue
        seen.add(key)
        valid.append(
            {
                "target": key,
                "institution_id": institution.id,
                "channel_id": channel.id,
                "label": f"{institution.short}·{channel.label}",
                "available": channel.primary() is not None,
            }
        )
    return valid, invalid


@server.tool(
    name="quali_batch",
    annotations=_READ_ONLY,
    description=(
        "【批量】多个主体 × 指定口径的批量核对，进程内直接查（**不需要**本地 HTTP 服务）。"
        "\n能答：一次最多 50 个主体 × 8 个口径；每格返回命中数、记录（可截断）、是否缓存、耗时、失败原因，"
        "外加按口径的汇总，方便逐条核对一批准入清单。"
        "\n答不了：不做主体自动解析、不跑全部口径（那是 quali_entity）、不做定时监测；"
        "需要人工过码的口径会逐格返回 captcha_required，工具不会替你输验证码。"
        "对源站有频控，concurrency 默认 2，别一次塞满。"
    ),
)
async def quali_batch(
    values: list[str],
    targets: list[str] | None = None,
    pairs: list[dict[str, str]] | None = None,
    mode: str = "auto",
    concurrency: int = 2,
    include_records: bool = True,
    max_records_per_cell: int = 20,
    timeout_ms: int = 30_000,
) -> str:
    # `pairs` 是文档里写下过的写法（[{"institution":"miit","channel":"icp_web"}]）。
    # 之前只在文档里出现、代码不认，于是静默跑成默认口径——这种"静默错"比报错更伤。
    if pairs is not None and not targets:
        if not pairs or any(not p.get("institution", "").strip() or not p.get("channel", "").strip() for p in pairs):
            return _fail("quali_batch", "bad_request", "pairs 需为非空列表，每一项都要填写 institution 和 channel。")
        targets = [
            f"{p.get('institution')}/{p.get('channel')}"
            for p in pairs
        ]
    started = time.perf_counter()
    if mode not in ("auto", "force_refresh"):
        return _fail(
            "quali_batch", "bad_request", f"mode={mode!r} 不是合法取值",
            hint="mode 只能是 auto 或 force_refresh。",
        )

    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        text = str(raw).strip()
        if text and text not in seen:
            seen.add(text)
            cleaned.append(text)
    if not cleaned:
        return _fail(
            "quali_batch", "bad_request", "values 为空",
            hint='传主体列表，例如 ["baidu.com", "腾讯控股有限公司"]。',
        )
    values_truncated = len(cleaned) > _MAX_BATCH_VALUES
    cleaned = cleaned[:_MAX_BATCH_VALUES]

    specs, invalid_targets = _parse_target_specs(targets)
    if not specs:
        return _fail(
            "quali_batch", "bad_request", "没有可执行的查询口径",
            hint="targets 写成 institution/channel，例如 [\"miit/icp_web\", \"cac/genai\"]；用 quali_institutions 查 id。",
            invalid_targets=invalid_targets,
        )
    targets_truncated = len(specs) > _MAX_BATCH_TARGETS
    specs = specs[:_MAX_BATCH_TARGETS]

    concurrency = max(1, min(int(concurrency or 2), 6))
    per_cell = max(0, min(int(max_records_per_cell or 0), _MAX_CELL_RECORDS))
    semaphore = asyncio.Semaphore(concurrency)

    async def cell(value: str, spec: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            cell_started = time.perf_counter()
            try:
                result = await asyncio.wait_for(
                    quick_query(spec["institution_id"], spec["channel_id"], value, mode=mode),
                    timeout=max(1.0, min(float(timeout_ms or 30_000), 180_000.0) / 1000),
                )
            except TimeoutError:
                return {
                    "target": spec["target"],
                    "ok": False,
                    "records_count": 0,
                    "error": {"kind": "timeout", "message": f"单格超过 {timeout_ms}ms"},
                    "elapsed_ms": int((time.perf_counter() - cell_started) * 1000),
                }
            except Exception as exc:  # noqa: BLE001
                log.exception("批量查询失败 value=%s target=%s", value, spec["target"])
                return {
                    "target": spec["target"],
                    "ok": False,
                    "records_count": 0,
                    "error": {"kind": "internal", "message": f"{type(exc).__name__}: {exc}"},
                    "elapsed_ms": int((time.perf_counter() - cell_started) * 1000),
                }
        result = _annotate_query(result)
        records = result.get("records") or []
        error = result.get("error")
        payload: dict[str, Any] = {
            "target": spec["target"],
            "institution_id": spec["institution_id"],
            "channel_id": spec["channel_id"],
            "ok": bool(result.get("ok")) and not error,
            "source_id": result.get("source_id"),
            "records_count": len(records),
            "cached": bool(result.get("cached")),
            "elapsed_ms": result.get("elapsed_ms"),
            "error": error,
            "hint": result.get("hint"),
        }
        for key in ("partial", "outcome", "pagination", "failed_paths", "stale_count"):
            if key in result:
                payload[key] = result[key]
        if error:
            payload["hint"] = (error.get("hint") if isinstance(error, dict) else None) or payload["hint"]
        if include_records and records and per_cell:
            payload["records"] = records[:per_cell]
            payload["records_truncated"] = len(records) > per_cell
        return payload

    matrix: list[dict[str, Any]] = []
    for value in cleaned:
        cells = await asyncio.gather(*(cell(value, spec) for spec in specs))
        matrix.append({"value": value, "cells": list(cells)})

    ok_cells = empty_cells = error_cells = records_total = partial_cells = 0
    by_target: dict[str, dict[str, int]] = {
        spec["target"]: {"ok": 0, "empty": 0, "error": 0, "records": 0} for spec in specs
    }
    for row in matrix:
        for item in row["cells"]:
            stats = by_target[item["target"]]
            partial_cells += int(bool(item.get("partial")))
            if not item.get("ok"):
                error_cells += 1
                stats["error"] += 1
            elif item.get("records_count"):
                ok_cells += 1
                stats["ok"] += 1
                records_total += int(item["records_count"])
                stats["records"] += int(item["records_count"])
            else:
                empty_cells += 1
                stats["empty"] += 1

    return _envelope(
        "quali_batch",
        True,
        summary={
            "values": len(cleaned),
            "targets": len(specs),
            "cells": len(cleaned) * len(specs),
            "ok_cells": ok_cells,
            "empty_cells": empty_cells,
            "error_cells": error_cells,
            "records_total": records_total,
            "partial_cells": partial_cells,
            "partial": bool(error_cells or partial_cells or values_truncated or targets_truncated or invalid_targets),
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "by_target": by_target,
        },
        targets=specs,
        matrix=matrix,
        invalid_targets=invalid_targets,
        limits={
            "max_values": _MAX_BATCH_VALUES,
            "max_targets": _MAX_BATCH_TARGETS,
            "concurrency": concurrency,
            "values_truncated": values_truncated,
            "targets_truncated": targets_truncated,
        },
    )


# --------------------------------------------------------------------------- 启动


@contextmanager
def _stdout_guard():
    """握手前的 stdout 全部改道 stderr。

    mcp 2.x 的 stdio 传输在 ``server.run()`` 里会把 fd 1 重定向到 stderr，但**之前**
    的初始化（建表、配置加载、第三方库 banner）还没被保护：这时往 stdout 写一个字符，
    客户端就会把整行当成协议帧解析失败。
    """
    original = sys.stdout
    sys.stdout = sys.stderr
    try:
        yield
    finally:
        sys.stdout = original


def _prepare() -> None:
    asyncio.run(init_db())


def run_stdio() -> None:
    """stdio 传输：给 Claude Desktop / Cursor / Cline 这类本地客户端用。"""
    with _stdout_guard():
        _prepare()
        log.info("QualiQuery MCP stdio 就绪（v%s）", __version__)
    server.run("stdio")


def _guard_public_bind(host: str) -> None:
    if host in _LOOPBACK_HOSTS or os.environ.get("QUALIQUERY_ALLOW_INSECURE_PUBLIC") == "1":
        return
    raise SystemExit(
        f"拒绝把 MCP HTTP 绑定到 {host}：这个传输没有认证机制。默认只监听 127.0.0.1，"
        "对外暴露请放在带认证的反向代理之后，并显式设置 QUALIQUERY_ALLOW_INSECURE_PUBLIC=1。"
    )


def run_http(host: str = "127.0.0.1", port: int | None = None, path: str = "/mcp") -> None:
    """streamable-http 传输：给支持远程 MCP 的客户端 / 容器部署用。"""
    port = int(port or config.mcp.port)
    _prepare()
    _guard_public_bind(host)
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    log.info("QualiQuery MCP streamable-http: http://%s:%d%s（v%s）", shown, port, path, __version__)
    server.run("streamable-http", host=host, port=port, streamable_http_path=path)
