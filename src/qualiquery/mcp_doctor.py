"""Isolated offline check of the exact stdio launcher written by mcp-install."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from tempfile import TemporaryDirectory
from typing import Any

from qualiquery import __version__
from qualiquery.mcp_install import build_server_entry

_REQUIRED = {
    "quali_demo",
    "quali_plan",
    "quali_entity",
    "quali_sources",
    "quali_institutions",
    "quali_query",
    "quali_batch",
}

_HINTS = {
    "dependency": '请在当前 Python 环境中执行 pip install "qualiquery[mcp]" 后重试。',
    "temporary_directory": "请检查临时目录权限和剩余空间。",
    "launch": "请检查当前环境的 QualiQuery 启动程序是否可执行。",
    "initialize": "握手失败，请检查 QualiQuery 与 MCP 依赖是否安装完整、版本是否一致。",
    "tools/list": "缺少必要工具或只读标记，请更新 QualiQuery 后重试。",
    "quali_institutions": "离线口径目录异常，请检查安装包是否完整。",
    "quali_sources": "数据源注册异常，请检查安装包是否包含适配器。",
    "quali_demo": "离线示例未返回预期的结构化数据，请更新 QualiQuery 后重试。",
    "shutdown": "子进程或临时目录清理失败，请检查文件占用。",
}


async def _check(report: dict[str, Any], timeout: float) -> None:
    import anyio
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    report["stage"] = "temporary_directory"
    with TemporaryDirectory(prefix="qualiquery-doctor-") as home, open(os.devnull, "w") as errlog:
        report["stage"] = "launch"
        entry = build_server_entry(home)
        entry["env"].update(TEMP=home, TMP=home, TMPDIR=home)
        server = StdioServerParameters(**entry, cwd=home)
        with anyio.fail_after(timeout):
            async with stdio_client(server, errlog=errlog) as streams, ClientSession(*streams) as client:
                report["stage"] = "initialize"
                hello = await client.initialize()
                if hello.server_info.name != "qualiquery" or hello.server_info.version != __version__:
                    raise ValueError("Unexpected server")
                report.update(
                    server_version=hello.server_info.version, protocol_version=hello.protocol_version
                )

                report["stage"] = "tools/list"
                tools = (await client.list_tools()).tools
                names = {tool.name for tool in tools}
                if missing := _REQUIRED - names:
                    report["missing_tools"] = sorted(missing)
                    raise ValueError("Incomplete tool list")
                if not all(t.annotations and t.annotations.read_only_hint is True for t in tools):
                    raise ValueError("Missing read-only hint")
                report["tools"] = sorted(names)

                async def call(name: str) -> dict[str, Any]:
                    report["stage"] = name
                    result = await client.call_tool(name, {})
                    data = result.structured_content
                    if result.is_error or not data or data.get("ok") is not True or data.get("tool") != name:
                        raise ValueError("Unexpected tool response")
                    return data

                catalog = await call("quali_institutions")
                if not catalog.get("items") or not catalog.get("categories", {}).get("algorithm"):
                    raise ValueError("Invalid catalog")
                report.update(institutions=len(catalog["items"]), categories=len(catalog["categories"]))
                sources = await call("quali_sources")
                if not sources.get("items"):
                    raise ValueError("Empty registry")
                report["sources"] = len(sources["items"])
                if (await call("quali_demo")).get("demo") is not True:
                    raise ValueError("Missing demo marker")
                report.update(demo=True, stage="shutdown")


def run_doctor(*, as_json: bool = False, timeout: float = 90) -> int:
    report: dict[str, Any] = {
        "ok": False,
        "transport": "stdio",
        "version": __version__,
        "stage": "dependency",
    }
    try:
        asyncio.run(_check(report, timeout))
    except TimeoutError:
        report["error"] = f"自检超过 {timeout:g} 秒，请检查启动程序和系统负载。"
    except Exception:
        # Exceptions can include server stderr, paths and config. Keep the report shareable.
        if report["stage"] == "dependency" and getattr(sys, "frozen", False):
            report["error"] = "缺少 MCP 组件，请重新安装完整的 QualiQuery 发布包。"
        else:
            report["error"] = _HINTS[report["stage"]]
    else:
        report.update(ok=True, stage="complete")

    if as_json:
        print(json.dumps(report, ensure_ascii=False))
    elif report["ok"]:
        print(
            f"QualiQuery {__version__} MCP stdio 自检通过（协议 {report['protocol_version']}）。\n"
            f"{len(report['tools'])} 个只读工具，{report['institutions']} 个部门，"
            f"{report['categories']} 个类别，{report['sources']} 个数据源，离线示例正常。\n"
            "仅验证本机启动与离线调用，未检查客户端配置、HTTP 服务或在线数据源。"
        )
    else:
        print(f"MCP stdio 自检失败 [{report['stage']}] {report['error']}", file=sys.stderr)
    return 0 if report["ok"] else 1
