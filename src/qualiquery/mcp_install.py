"""``qualiquery mcp-install`` 的实现：把 MCP server 与 Skill 写入各主流 AI 客户端。

设计约束：
- 只写目标配置文件本身。DSH 走官方 MCP Connector：在 profile 的
  ``cordis.patch.yml`` 追加以 ``mcp-server-qualiquery`` 为 id 的顶层连接器行，
  不安装插件 bundle，也不改 profile 的 ``package.json`` / 插件列表。
- JSON / TOML / YAML 必须先成功解析并校验结构，再原子替换；解析失败或结构异常时绝不覆盖。
- 保留 JSON 顶层其它键与其它 ``mcpServers`` 条目；TOML 保留其它表、键与注释；
  DSH profile patch 保留其它行、注释与原有写法。
- 改动前把原文件备份为 ``<name>.qualiquery.bak``；内容不变时不重写、不产生备份。
- 所有配置都先写同目录临时文件，再用 ``os.replace`` 原子落盘。
"""

from __future__ import annotations

import copy
import importlib.util
import json
import math
import os
import re
import stat
import sys
import sysconfig
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from qualiquery import __version__

BACKUP_SUFFIX = ".qualiquery.bak"
SERVER_KEY = "qualiquery"
SKILL_NAME = "qualiquery"
TEXT_ENCODING = "utf-8"

DSH_CONNECTOR_ID = "mcp-server-qualiquery"
DSH_MANAGER_SERVER_MODULE = "@deepseek-ai/dsh-mcp-manager/server"
DSH_PROFILE_DEFAULT = "desktop"
DSH_PATCH_FILENAME = "cordis.patch.yml"
DSH_TOOL_CALL_TIMEOUT_MS = 190000
DSH_MCP_HTTP_PORT = 16182
DSH_MCP_HTTP_URL_TEMPLATE = "http://127.0.0.1:{port}/mcp"
DSH_CONNECTOR_NOTE = (
    "DSH 连接器配置为 profile 级：只改写了 cordis.patch.yml 中的 "
    f"{DSH_CONNECTOR_ID} 行，未安装插件，也未修改 profile 的 package.json。"
)
DSH_NEXT_STEP_TEMPLATE = (
    "已把 QualiQuery 的 MCP connector 行写入 DSH profile patch（{patch_path}）。"
    "DSH 默认走 streamable-HTTP（{url}）；请确认 QualiQuery 服务已启动（serve 默认开启内嵌 MCP HTTP），"
    "再重启 DSH 或新开会话，然后打开「插件 → 连接器」查看。"
)

_MISSING = object()
_SCOPE_USER = "user"
_SCOPE_PROJECT = "project"
_SCOPES = (_SCOPE_USER, _SCOPE_PROJECT)


class _MCPError(Exception):
    """预期内的安装/卸载错误，消息直接面向用户。"""


@dataclass(frozen=True)
class ClientSpec:
    """一个客户端的静态能力描述。"""

    name: str
    label: str
    scopes: tuple[str, ...]
    kind: str  # json / toml / dsh
    skill_layout: str | None  # claude / agents / None


CLIENT_SPECS: tuple[ClientSpec, ...] = (
    ClientSpec("claude-code", "Claude Code", ("user", "project"), "json", "claude"),
    ClientSpec("codex", "Codex", ("user", "project"), "toml", "agents"),
    ClientSpec("cursor", "Cursor", ("user", "project"), "json", "agents"),
    ClientSpec("vscode", "VS Code", ("user", "project"), "json", "agents"),
    ClientSpec("cline", "Cline", ("user",), "json", "agents"),
    ClientSpec("claude-desktop", "Claude Desktop", ("user",), "json", None),
    ClientSpec("windsurf", "Windsurf", ("user",), "json", "agents"),
    ClientSpec("gemini", "Gemini CLI", ("user", "project"), "json", "agents"),
    ClientSpec("dsh", "DeepSeek Harness", ("user", "project"), "dsh", "agents"),
)
CLIENT_NAMES: tuple[str, ...] = tuple(spec.name for spec in CLIENT_SPECS)
_CLIENTS_BY_NAME: dict[str, ClientSpec] = {spec.name: spec for spec in CLIENT_SPECS}


# ---------------------------------------------------------------------------
# 路径与平台
# ---------------------------------------------------------------------------


def _absolute_path(value: Path | str) -> Path:
    """转为绝对路径并规范化 ``..``，但不解析符号链接。"""
    return Path(os.path.abspath(os.path.expanduser(os.fspath(value))))


def _platform_name(platform: str | None = None) -> str:
    raw = (platform if platform is not None else sys.platform).lower()
    if raw in {"windows", "win32", "win64", "nt", "cygwin", "msys"} or raw.startswith("win"):
        return "windows"
    if raw in {"darwin", "macos", "mac", "osx"}:
        return "macos"
    return "linux"


def _env_absolute_path(env: Mapping[str, str], key: str) -> Path | None:
    raw = env.get(key, "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        return None
    return Path(os.path.abspath(path))


def user_data_root(
    *,
    home: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path:
    """跨平台用户数据根目录（QualiQuery 的父目录）。"""
    home_path = Path(home).expanduser() if home is not None else Path.home()
    env_map = os.environ if env is None else env
    osname = _platform_name(platform)
    if osname == "windows":
        local = _env_absolute_path(env_map, "LOCALAPPDATA")
        base = local if local is not None else home_path / "AppData" / "Local"
        return base / "QualiQuery"
    if osname == "macos":
        return home_path / "Library" / "Application Support" / "QualiQuery"
    xdg = _env_absolute_path(env_map, "XDG_DATA_HOME")
    base = xdg if xdg is not None else home_path / ".local" / "share"
    return base / "QualiQuery"


def find_source_checkout_root(start: Path | str | None = None) -> Path | None:
    """从 ``start``（默认本文件所在目录）向上寻找源码 checkout 根。

    条件：同时包含 ``pyproject.toml`` 与 ``qualiquery`` 包目录（``src/qualiquery``
    或 ``qualiquery``）。
    """
    if start is None:
        base = Path(__file__).resolve().parent
    else:
        candidate = Path(start).expanduser()
        if candidate.exists() and candidate.is_file():
            candidate = candidate.resolve().parent
        else:
            candidate = candidate.resolve()
        base = candidate
    for parent in (base, *base.parents):
        if not (parent / "pyproject.toml").is_file():
            continue
        if (parent / "src" / "qualiquery").is_dir() or (parent / "qualiquery").is_dir():
            return parent
    return None


def resolve_data_dir(
    cli_data_dir: Path | str | None = None,
    *,
    home: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    module_file: Path | str | None = None,
) -> Path:
    """按 优先级 CLI > ``QUALIQUERY_HOME`` > 源码 checkout > 用户数据目录 解析数据目录。"""
    env_map = os.environ if env is None else env
    if cli_data_dir is not None and str(cli_data_dir).strip():
        return _absolute_path(cli_data_dir)
    env_home = str(env_map.get("QUALIQUERY_HOME", "")).strip()
    if env_home:
        return _absolute_path(env_home)
    module_path = Path(module_file).expanduser() if module_file is not None else Path(__file__)
    module_dir = _absolute_path(module_path).parent.resolve()
    checkout = find_source_checkout_root(module_dir)
    # 仓库下的 .venv、冻结程序和解包目录也有 qualiquery 包，不能把它们当成源码。
    if checkout is not None and module_dir in (checkout / "src" / "qualiquery", checkout / "qualiquery"):
        return checkout
    return user_data_root(home=home, env=env_map) / "mcp-home"


def _get_spec(client: str) -> ClientSpec:
    spec = _CLIENTS_BY_NAME.get(client)
    if spec is None:
        raise ValueError(f"未知客户端：{client}")
    return spec


def _validate_scope(scope: str) -> None:
    if scope not in _SCOPES:
        raise ValueError(f"未知 scope：{scope}")


def client_config_path(
    client: str,
    scope: str,
    *,
    home: Path | str,
    project_root: Path | str,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path | None:
    """返回客户端 MCP 配置文件路径。

    DSH 走官方 MCP Connectors：无论 user 还是 project scope，连接器行都写入
    profile 的 ``cordis.patch.yml``（DSH 连接器配置是 profile 级，不是项目级）。
    """
    spec = _get_spec(client)
    _validate_scope(scope)
    if scope not in spec.scopes:
        raise ValueError(f"{spec.label} 不支持 {scope} 作用域")
    home_path = Path(home).expanduser()
    project_path = Path(project_root).expanduser()
    env_map = os.environ if env is None else env
    osname = _platform_name(platform)

    if client == "claude-code":
        return home_path / ".claude.json" if scope == _SCOPE_USER else project_path / ".mcp.json"
    if client == "codex":
        if scope == _SCOPE_USER:
            codex_home = _env_absolute_path(env_map, "CODEX_HOME")
            base = codex_home if codex_home is not None else home_path / ".codex"
        else:
            base = project_path / ".codex"
        return base / "config.toml"
    if client == "cursor":
        base = home_path / ".cursor" if scope == _SCOPE_USER else project_path / ".cursor"
        return base / "mcp.json"
    if client == "vscode":
        if scope == _SCOPE_USER:
            copilot_home = _env_absolute_path(env_map, "COPILOT_HOME")
            base = copilot_home if copilot_home is not None else home_path / ".copilot"
            return base / "mcp-config.json"
        return project_path / ".mcp.json"
    if client == "cline":
        return home_path / ".cline" / "data" / "settings" / "cline_mcp_settings.json"
    if client == "claude-desktop":
        if osname == "windows":
            appdata = _env_absolute_path(env_map, "APPDATA")
            base = appdata if appdata is not None else home_path / "AppData" / "Roaming"
            return base / "Claude" / "claude_desktop_config.json"
        if osname == "macos":
            return home_path / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        return home_path / ".config" / "Claude" / "claude_desktop_config.json"
    if client == "windsurf":
        return home_path / ".codeium" / "windsurf" / "mcp_config.json"
    if client == "gemini":
        base = home_path / ".gemini" if scope == _SCOPE_USER else project_path / ".gemini"
        return base / "settings.json"
    if client == "dsh":
        return dsh_profile_patch_path(home_path, env_map)
    raise ValueError(f"未知客户端：{client}")


def client_skill_path(
    client: str,
    scope: str,
    *,
    home: Path | str,
    project_root: Path | str,
) -> Path | None:
    """返回客户端 Skill 的 SKILL.md 目标路径；不安装 Skill 的客户端返回 None。"""
    spec = _get_spec(client)
    _validate_scope(scope)
    if scope not in spec.scopes:
        raise ValueError(f"{spec.label} 不支持 {scope} 作用域")
    if spec.skill_layout is None:
        return None
    base = Path(home).expanduser() if scope == _SCOPE_USER else Path(project_root).expanduser()
    if spec.skill_layout == "claude":
        return base / ".claude" / "skills" / SKILL_NAME / "SKILL.md"
    return base / ".agents" / "skills" / SKILL_NAME / "SKILL.md"


def _dsh_profile_name(env: Mapping[str, str]) -> str:
    raw = str(env.get("DSH_PROFILE", "")).strip()
    if not raw or raw in {".", ".."} or re.search(r"[/\\]", raw):
        return DSH_PROFILE_DEFAULT
    return raw


def dsh_profile_patch_path(
    home: Path | str,
    env: Mapping[str, str] | None = None,
) -> Path:
    """DSH profile 的 ``cordis.patch.yml`` 路径。

    优先级：``DSH_PROFILE_DIR``（绝对路径）> ``DSH_HOME/profiles/<profile>/`` >
    ``<home>/.dsh/profiles/<profile>/``；``<profile>`` 取 ``DSH_PROFILE``，默认 ``desktop``。
    """
    env_map: Mapping[str, str] = os.environ if env is None else env
    profile_dir = _env_absolute_path(env_map, "DSH_PROFILE_DIR")
    if profile_dir is not None:
        return profile_dir / DSH_PATCH_FILENAME
    profile = _dsh_profile_name(env_map)
    dsh_home = _env_absolute_path(env_map, "DSH_HOME")
    base = dsh_home if dsh_home is not None else Path(home).expanduser() / ".dsh"
    return base / "profiles" / profile / DSH_PATCH_FILENAME


# ---------------------------------------------------------------------------
# 启动器与 MCP 条目
# ---------------------------------------------------------------------------


def _console_script_candidates() -> tuple[str, ...]:
    return ("qualiquery.exe",) if os.name == "nt" else ("qualiquery",)


def _find_console_script() -> Path | None:
    """优先使用当前解释器环境 scripts 目录里的 console script 绝对路径。"""
    try:
        scripts_dir = sysconfig.get_path("scripts")
    except Exception:  # noqa: BLE001
        return None
    if not scripts_dir:
        return None
    for filename in _console_script_candidates():
        candidate = Path(scripts_dir) / filename
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _launcher_command() -> tuple[str, list[str]]:
    # 打包后的桌面 sidecar exe 同时充当 CLI（见 scripts/desktop_server.py）；
    # 它没有同级的 qualiquery.exe console script，直接调用自己 + `mcp` 子命令。
    if getattr(sys, "frozen", False):
        return sys.executable, ["mcp"]
    script = _find_console_script()
    if script is not None:
        return str(script), ["mcp"]
    return sys.executable, ["-m", "qualiquery.main", "mcp"]


def server_env(data_dir: Path | str) -> dict[str, str]:
    """MCP server 的环境变量：只写数据目录与 UTF-8 相关项，不复制整个 os.environ。"""
    return {
        "QUALIQUERY_HOME": str(_absolute_path(data_dir)),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def build_server_entry(
    data_dir: Path | str,
    *,
    include_type: bool = False,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """生成客户端 ``mcpServers.qualiquery`` 条目。"""
    command, args = _launcher_command()
    entry: dict[str, Any] = {}
    if include_type:
        entry["type"] = "stdio"
    entry["command"] = command
    entry["args"] = list(args)
    entry["env"] = server_env(data_dir)
    if extra:
        entry.update(extra)
    return entry


def _server_entry_for(spec: ClientSpec, data_dir: Path | str) -> dict[str, Any]:
    if spec.name in ("claude-code", "vscode"):
        return build_server_entry(data_dir, include_type=True)
    if spec.name == "cline":
        return build_server_entry(
            data_dir,
            include_type=False,
            extra={"disabled": False, "autoApprove": []},
        )
    return build_server_entry(data_dir, include_type=False)


# ---------------------------------------------------------------------------
# 包内 Skill
# ---------------------------------------------------------------------------


def canonical_skill_path() -> Path:
    """包内 Skill 真源（作为安装时复制的内容来源）。"""
    return Path(__file__).resolve().parent / "skills" / SKILL_NAME / "SKILL.md"


_FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)


def parse_skill_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """解析 SKILL.md 的 YAML frontmatter，返回 (meta, 正文)。"""
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return {}, text
    try:
        loaded = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise ValueError(f"SKILL.md frontmatter YAML 解析失败：{exc}") from exc
    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        raise ValueError("SKILL.md frontmatter 不是 YAML 映射")
    return loaded, text[match.end() :]


# ---------------------------------------------------------------------------
# 原子写入与备份
# ---------------------------------------------------------------------------


@dataclass
class FileOp:
    """针对单个文件的操作结果。"""

    path: Path
    action: str
    changed: bool
    written: bool = False
    backup_path: Path | None = None
    existed: bool = False


def _backup_path(path: Path) -> Path:
    return path.with_name(path.name + BACKUP_SUFFIX)


def _atomic_write_bytes(path: Path, data: bytes, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, mode)
        os.replace(temp_path, path)
    except BaseException:
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise


def _read_existing_bytes(path: Path) -> bytes | None:
    if path.is_dir():
        raise _MCPError(f"{path} 是目录，不能作为配置文件写入")
    try:
        if not path.exists():
            return None
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _commit_file(
    path: Path,
    new_bytes: bytes,
    original_bytes: bytes | None,
    *,
    dry_run: bool,
    backup: bool = True,
    mode: int | None = None,
) -> FileOp:
    existed = original_bytes is not None
    if dry_run:
        return FileOp(
            path=path,
            action="would-update" if existed else "would-create",
            changed=True,
            backup_path=_backup_path(path) if existed and backup else None,
            existed=existed,
        )
    file_mode = mode
    if file_mode is None:
        if existed:
            try:
                file_mode = stat.S_IMODE(path.stat().st_mode)
            except OSError:
                file_mode = 0o600
        else:
            file_mode = 0o600
    backup_path: Path | None = None
    if existed and backup:
        backup_path = _backup_path(path)
        assert original_bytes is not None
        _atomic_write_bytes(backup_path, original_bytes, mode=file_mode)
    _atomic_write_bytes(path, new_bytes, mode=file_mode)
    return FileOp(
        path=path,
        action="updated" if existed else "created",
        changed=True,
        written=True,
        backup_path=backup_path,
        existed=existed,
    )


# ---------------------------------------------------------------------------
# JSON 客户端配置
# ---------------------------------------------------------------------------


def _load_json_document(path: Path, original: bytes) -> dict[str, Any]:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise _MCPError(f"{path} 的 JSON 中存在重复键，重写会丢失配置；未修改文件")
        return result

    def finite_number(raw: str) -> float:
        number = float(raw)
        if not math.isfinite(number):
            raise _MCPError(f"{path} 的 JSON 含非有限数值；未修改文件")
        return number

    try:
        text = original.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _MCPError(f"{path} 不是有效的 UTF-8 JSON：{exc}；未修改文件") from exc
    try:
        loaded = json.loads(text, object_pairs_hook=unique_object, parse_constant=finite_number, parse_float=finite_number)
    except json.JSONDecodeError as exc:
        raise _MCPError(
            f"{path} JSON 解析失败（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}；未修改文件"
        ) from exc
    if not isinstance(loaded, dict):
        raise _MCPError(f"{path} 顶层不是 JSON 对象；未修改文件")
    return loaded


def _merge_stdio_entry(
    path: Path, existing: dict[str, Any], entry: dict[str, Any], *, force: bool
) -> dict[str, Any]:
    """保留客户端附加字段与额外环境变量，避免混合远程地址和本地启动命令。"""
    remote_keys = {
        "url", "serverUrl", "httpUrl", "headers", "http_headers", "env_http_headers", "bearer_token_env_var",
    }
    conflicts = remote_keys.intersection(existing)
    for key in ("type", "transport"):
        if key in existing and existing[key] != "stdio":
            conflicts.add(key)
    env = existing.get("env", {})
    if not isinstance(env, dict):
        conflicts.add("env")
        env = {}
    if conflicts and not force:
        raise _MCPError(
            f"{path} 的 qualiquery 条目含与 stdio 不兼容的字段（{', '.join(sorted(conflicts))}）；"
            "未修改文件。请手动处理，或使用 --force 移除冲突字段并改为 stdio。"
        )
    merged = {key: value for key, value in existing.items() if key not in conflicts}
    for key, value in entry.items():
        if key not in merged or key in ("type", "command", "args"):
            merged[key] = value
    merged["env"] = {**env, **entry["env"]}
    return merged


def _install_json_config(
    path: Path,
    entry: dict[str, Any],
    *,
    dry_run: bool,
    force: bool,
    backup: bool,
) -> FileOp:
    original = _read_existing_bytes(path)
    if original is None:
        doc: dict[str, Any] = {"mcpServers": {SERVER_KEY: entry}}
    else:
        doc = _load_json_document(path, original)
        if "mcpServers" in doc:
            servers = doc["mcpServers"]
            if not isinstance(servers, dict):
                raise _MCPError(f"{path} 的 mcpServers 不是 JSON 对象；未修改文件")
        else:
            servers = {}
            doc["mcpServers"] = servers
        existing = servers.get(SERVER_KEY, _MISSING)
        merged = entry
        if isinstance(existing, dict):
            merged = _merge_stdio_entry(path, existing, entry, force=force)
        elif existing is not _MISSING and not force:
            raise _MCPError(
                f"{path} 的 mcpServers.qualiquery 不是对象；未修改文件。"
                "请手动移除该条目，或使用 --force 覆盖。"
            )
        if existing is not _MISSING and merged == existing and not force:
            return FileOp(path=path, action="unchanged", changed=False, existed=True)
        servers[SERVER_KEY] = merged
    new_bytes = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode(TEXT_ENCODING)
    if original is not None and new_bytes == original:
        return FileOp(path=path, action="unchanged", changed=False, existed=True)
    return _commit_file(path, new_bytes, original, dry_run=dry_run, backup=backup)



def _uninstall_json_config(path: Path, *, dry_run: bool, backup: bool) -> FileOp:
    original = _read_existing_bytes(path)
    if original is None:
        return FileOp(path=path, action="not-present", changed=False, existed=False)
    doc = _load_json_document(path, original)
    if "mcpServers" not in doc:
        return FileOp(path=path, action="not-present", changed=False, existed=True)
    servers = doc["mcpServers"]
    if not isinstance(servers, dict):
        raise _MCPError(f"{path} 的 mcpServers 不是 JSON 对象；未修改文件")
    if SERVER_KEY not in servers:
        return FileOp(path=path, action="not-present", changed=False, existed=True)
    servers.pop(SERVER_KEY)
    new_bytes = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode(TEXT_ENCODING)
    return _commit_file(path, new_bytes, original, dry_run=dry_run, backup=backup)


# ---------------------------------------------------------------------------
# Codex TOML 配置
# ---------------------------------------------------------------------------


def _advance_toml_multiline_state(line: str, state: str) -> str:
    """追踪跨行三引号字符串状态，避免把字符串内容误认成表头。"""
    index = 0
    length = len(line)
    while index < length:
        if state == "normal":
            char = line[index]
            if char == "#":
                break
            if char == '"':
                if line.startswith('"""', index):
                    state = "basic3"
                    index += 3
                    continue
                index += 1
                while index < length:
                    if line[index] == "\\":
                        index += 2
                        continue
                    if line[index] == '"':
                        index += 1
                        break
                    index += 1
                continue
            if char == "'":
                if line.startswith("'''", index):
                    state = "literal3"
                    index += 3
                    continue
                index += 1
                while index < length:
                    if line[index] == "'":
                        index += 1
                        break
                    index += 1
                continue
            index += 1
        elif state == "basic3":
            if line[index] == "\\":
                index += 2
                continue
            if line.startswith('"""', index):
                end = index
                while end < length and line[end] == '"':
                    end += 1
                state = "normal"
                index = end
                continue
            index += 1
        else:  # literal3
            if line.startswith("'''", index):
                end = index
                while end < length and line[end] == "'":
                    end += 1
                state = "normal"
                index = end
                continue
            index += 1
    return state


def _parse_toml_header(line: str) -> tuple[tuple[str, ...], bool] | None:
    """解析 ``[a.b]`` / ``[[a.b]]`` 表头；失败返回 None。"""
    stripped = line.strip()
    if not stripped.startswith("["):
        return None
    is_array = stripped.startswith("[[")
    closing = "]]" if is_array else "]"
    index = 2 if is_array else 1
    length = len(stripped)
    keys: list[str] = []
    while True:
        while index < length and stripped[index] in " \t":
            index += 1
        if index >= length:
            return None
        char = stripped[index]
        if char == '"':
            index += 1
            chars: list[str] = []
            closed = False
            while index < length:
                if stripped[index] == "\\":
                    if index + 1 >= length:
                        return None
                    chars.append(stripped[index : index + 2])
                    index += 2
                    continue
                if stripped[index] == '"':
                    index += 1
                    closed = True
                    break
                chars.append(stripped[index])
                index += 1
            if not closed:
                return None
            keys.append("".join(chars))
        elif char == "'":
            end = stripped.find("'", index + 1)
            if end < 0:
                return None
            keys.append(stripped[index + 1 : end])
            index = end + 1
        else:
            start = index
            while index < length and (stripped[index].isalnum() or stripped[index] in "_-"):
                index += 1
            if index == start:
                return None
            keys.append(stripped[start:index])
        while index < length and stripped[index] in " \t":
            index += 1
        if index < length and stripped[index] == ".":
            index += 1
            continue
        if stripped.startswith(closing, index):
            index += len(closing)
            break
        return None
    rest = stripped[index:].strip()
    if rest and not rest.startswith("#"):
        return None
    return tuple(keys), is_array


def _scan_toml_headers(text: str) -> list[tuple[int, tuple[str, ...] | None, bool]]:
    """返回 (行号, 键路径或 None, 是否数组表)；只把三引号字符串外的表头当边界。"""
    headers: list[tuple[int, tuple[str, ...] | None, bool]] = []
    state = "normal"
    for line_number, line in enumerate(text.splitlines()):
        if state == "normal" and line.lstrip().startswith("["):
            parsed = _parse_toml_header(line)
            if parsed is not None:
                path, is_array = parsed
                headers.append((line_number, path, is_array))
            else:
                headers.append((line_number, None, line.lstrip().startswith("[[")))
        state = _advance_toml_multiline_state(line, state)
    return headers


def _qualiquery_section_ranges(
    text: str,
    headers: Sequence[tuple[int, tuple[str, ...] | None, bool]],
) -> list[tuple[int, int]]:
    """找出所有 ``[mcp_servers.qualiquery]``（含子表）所在行区间 [start, end)。"""
    lines = text.splitlines(keepends=True)
    ranges: list[tuple[int, int]] = []
    for position, (line_number, path, _is_array) in enumerate(headers):
        if path is None or len(path) < 2 or path[:2] != ("mcp_servers", SERVER_KEY):
            continue
        end = headers[position + 1][0] if position + 1 < len(headers) else len(lines)
        start = line_number
        trimmed = end
        # 紧邻下一个表头的空行与注释留给下一个表，不随本段一起删除。
        while trimmed > start + 1:
            previous = lines[trimmed - 1].strip()
            if not previous or previous.startswith("#"):
                trimmed -= 1
            else:
                break
        if trimmed > start:
            ranges.append((start, trimmed))
    return ranges


def _toml_key(key: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return key
    return json.dumps(key, ensure_ascii=False)


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        pairs = ", ".join(f"{_toml_key(str(k))} = {_toml_value(v)}" for k, v in value.items())
        return "{ " + pairs + " }"
    raise _MCPError(f"无法序列化为 TOML 的值类型：{type(value).__name__}")


def _render_codex_section(entry: dict[str, Any]) -> str:
    lines = [f"[mcp_servers.{SERVER_KEY}]"]
    for key in ("command", "args", "env"):
        if key not in entry:
            raise _MCPError(f"Codex 条目缺少字段 {key}")
    ordered = ["command", "args", "env"]
    ordered += [key for key in entry if key not in ("command", "args", "env")]
    for key in ordered:
        lines.append(f"{_toml_key(str(key))} = {_toml_value(entry[key])}")
    return "\n".join(lines) + "\n"



def _masked_join(text: str, ranges: Sequence[tuple[int, int]]) -> str:
    lines = text.splitlines(keepends=True)
    mask = [False] * len(lines)
    for start, end in ranges:
        for line_number in range(start, end):
            mask[line_number] = True
    return "".join(line for index, line in enumerate(lines) if not mask[index])


def _replace_codex_section(text: str, ranges: Sequence[tuple[int, int]], entry: dict[str, Any]) -> str:
    kept = _masked_join(text, ranges)
    section = _render_codex_section(entry)
    base = kept.rstrip()
    if base:
        return base + "\n\n" + section
    return section


def _remove_toml_sections(text: str, ranges: Sequence[tuple[int, int]]) -> str:
    kept = _masked_join(text, ranges)
    if kept.strip():
        return kept.rstrip() + "\n"
    return ""


def _decode_toml(path: Path, original: bytes) -> str:
    try:
        return original.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _MCPError(f"{path} 不是有效的 UTF-8 TOML：{exc}；未修改文件") from exc


def _load_toml_document(path: Path, text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise _MCPError(f"{path} TOML 解析失败：{exc}；未修改文件") from exc


def _install_toml_config(
    path: Path,
    entry: dict[str, Any],
    *,
    dry_run: bool,
    force: bool,
    backup: bool,
) -> FileOp:
    original = _read_existing_bytes(path)
    if original is None:
        original_text = ""
        doc: dict[str, Any] = {}
    else:
        original_text = _decode_toml(path, original)
        doc = _load_toml_document(path, original_text)
        if "mcp_servers" in doc and not isinstance(doc["mcp_servers"], dict):
            raise _MCPError(f"{path} 的 mcp_servers 不是 TOML 表；未修改文件")
    servers = doc.get("mcp_servers", {})
    existing = servers.get(SERVER_KEY, _MISSING) if isinstance(servers, dict) else _MISSING
    if existing is not _MISSING and not isinstance(existing, dict):
        raise _MCPError(f"{path} 的 mcp_servers.qualiquery 不是表（可能为数组表）；未修改文件")
    merged = entry
    if isinstance(existing, dict):
        merged = _merge_stdio_entry(path, existing, entry, force=force)
    if existing is not _MISSING and merged == existing and not force:
        return FileOp(path=path, action="unchanged", changed=False, existed=True)

    headers = _scan_toml_headers(original_text) if original is not None else []
    ranges = _qualiquery_section_ranges(original_text, headers) if original is not None else []
    if existing is not _MISSING and not ranges:
        raise _MCPError(
            f"{path} 已存在非标准写法的 mcp_servers.qualiquery（内联表或点分键）；"
            "为避免破坏原文件未做修改，请手动移除后重试"
        )
    new_text = _replace_codex_section(original_text, ranges, merged)
    try:
        new_doc = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        raise _MCPError(f"改写 {path} 后的 TOML 校验失败（原文件未修改）：{exc}") from exc
    expected = copy.deepcopy(doc)
    expected_servers = expected.setdefault("mcp_servers", {})
    if not isinstance(expected_servers, dict):
        raise _MCPError(f"{path} 的 mcp_servers 不是 TOML 表；未修改文件")
    expected_servers[SERVER_KEY] = merged
    if new_doc != expected:
        raise _MCPError(f"改写 {path} 后校验失败（其它内容未能完整保留），原文件未修改")
    new_bytes = new_text.encode(TEXT_ENCODING)
    if original is not None and new_bytes == original:
        return FileOp(path=path, action="unchanged", changed=False, existed=True)
    return _commit_file(path, new_bytes, original, dry_run=dry_run, backup=backup)



def _uninstall_toml_config(path: Path, *, dry_run: bool, backup: bool) -> FileOp:
    original = _read_existing_bytes(path)
    if original is None:
        return FileOp(path=path, action="not-present", changed=False, existed=False)
    text = _decode_toml(path, original)
    doc = _load_toml_document(path, text)
    if "mcp_servers" not in doc:
        return FileOp(path=path, action="not-present", changed=False, existed=True)
    servers = doc["mcp_servers"]
    if not isinstance(servers, dict):
        raise _MCPError(f"{path} 的 mcp_servers 不是 TOML 表；未修改文件")
    if SERVER_KEY not in servers:
        return FileOp(path=path, action="not-present", changed=False, existed=True)
    existing = servers[SERVER_KEY]
    if not isinstance(existing, dict):
        raise _MCPError(f"{path} 的 mcp_servers.qualiquery 不是 TOML 表；未修改文件")
    ranges = _qualiquery_section_ranges(text, _scan_toml_headers(text))
    if not ranges:
        raise _MCPError(
            f"{path} 的 mcp_servers.qualiquery 不是标准 [mcp_servers.qualiquery] 表"
            "（可能为内联表或点分键）；为避免破坏原文件未做修改，请手动移除"
        )
    new_text = _remove_toml_sections(text, ranges)
    try:
        new_doc = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        raise _MCPError(f"移除 {path} 中 qualiquery 后 TOML 校验失败（原文件未修改）：{exc}") from exc
    expected = copy.deepcopy(doc)
    expected_servers = expected["mcp_servers"]
    expected_servers.pop(SERVER_KEY, None)
    if not expected_servers:
        expected.pop("mcp_servers", None)
    actual = new_doc
    if actual.get("mcp_servers") == {}:
        actual = {key: value for key, value in actual.items() if key != "mcp_servers"}
    if actual != expected:
        raise _MCPError(f"移除 {path} 中 qualiquery 后校验失败（其它内容未能完整保留），原文件未修改")
    new_bytes = new_text.encode(TEXT_ENCODING)
    return _commit_file(path, new_bytes, original, dry_run=dry_run, backup=backup)


# ---------------------------------------------------------------------------
# DSH profile patch（官方 MCP Connectors / mcp-manager）
# ---------------------------------------------------------------------------


def _mcp_http_port(data_dir: Path) -> int:
    """读取数据目录配置里的 MCP HTTP 端口；缺失/损坏时回退默认值。"""
    try:
        raw = yaml.safe_load((data_dir / "config.yml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return DSH_MCP_HTTP_PORT
    mcp = raw.get("mcp") if isinstance(raw, dict) else None
    port = mcp.get("port") if isinstance(mcp, dict) else None
    if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536:
        return port
    return DSH_MCP_HTTP_PORT


def build_dsh_connector_item(data_dir: Path | str, *, port: int | None = None) -> dict[str, Any]:
    """生成写入 profile ``cordis.patch.yml`` 的 mcp-manager 连接器行。

    默认走 streamable-HTTP：地址取数据目录 config.yml 的 ``mcp.port``，
    随 ``qualiquery serve`` 启动的内嵌 MCP HTTP 服务；不需要 DSH 拉子进程。
    """
    data_path = _absolute_path(data_dir)
    if port is None:
        port = _mcp_http_port(data_path)
    return {
        "id": DSH_CONNECTOR_ID,
        "name": DSH_MANAGER_SERVER_MODULE,
        "config": {
            "serverName": SERVER_KEY,
            "transport": "streamable-http",
            "url": DSH_MCP_HTTP_URL_TEMPLATE.format(port=port),
            "toolCallTimeoutMs": DSH_TOOL_CALL_TIMEOUT_MS,
        },
    }


def _render_dsh_items(items: Sequence[Any]) -> str:
    return yaml.safe_dump(
        list(items),
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=4096,
    )


def _decode_dsh_patch(path: Path, original: bytes) -> str:
    try:
        return original.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _MCPError(f"{path} 不是有效的 UTF-8 YAML：{exc}；未修改文件") from exc


def _dsh_has_only_comments(text: str) -> bool:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped in {"---", "..."}:
            continue
        return False
    return True


def _load_dsh_patch(path: Path, text: str) -> tuple[list[Any], yaml.nodes.SequenceNode | None]:
    try:
        loaded = yaml.safe_load(text)
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        raise _MCPError(f"{path} YAML 解析失败：{exc}；未修改文件") from exc
    if loaded is None:
        if not _dsh_has_only_comments(text):
            raise _MCPError(f"{path} 顶层不是 YAML 列表；未修改文件")
        loaded = []
    elif not isinstance(loaded, list):
        raise _MCPError(f"{path} 顶层不是 YAML 列表；未修改文件")
    if root is None:
        return loaded, None
    if not isinstance(root, yaml.nodes.SequenceNode):
        raise _MCPError(f"{path} 顶层不是 YAML 列表；未修改文件")
    return loaded, root


def _yaml_content_end(node: yaml.nodes.Node) -> int:
    """item 最后一个实际 token 的结束偏移（不含尾随空行/注释）。"""
    if isinstance(node, yaml.nodes.ScalarNode):
        return node.end_mark.index
    if not node.value:
        return node.end_mark.index
    best = node.start_mark.index
    if isinstance(node, yaml.nodes.MappingNode):
        for key_node, value_node in node.value:
            best = max(best, _yaml_content_end(key_node), _yaml_content_end(value_node))
    else:
        for child in node.value:
            best = max(best, _yaml_content_end(child))
    return best


def _top_level_dash_line_starts(text: str) -> list[int]:
    starts: list[int] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if content.startswith("-") and (len(content) == 1 or content[1] in " \t"):
            starts.append(offset)
        offset += len(line)
    return starts


def _dsh_block_ranges(
    path: Path,
    text: str,
    root: yaml.nodes.SequenceNode,
) -> list[tuple[int, int]]:
    starts = _top_level_dash_line_starts(text)
    if len(starts) != len(root.value):
        raise _MCPError(f"{path} 的顶层列表写法无法安全定位条目；未修改文件")
    ranges: list[tuple[int, int]] = []
    for index, node in enumerate(root.value):
        start = starts[index]
        content_end = _yaml_content_end(node)
        newline = text.find("\n", content_end)
        end = len(text) if newline == -1 else newline + 1
        if end < start or (index + 1 < len(starts) and end > starts[index + 1]):
            raise _MCPError(f"{path} 的顶层列表写法无法安全定位条目；未修改文件")
        ranges.append((start, end))
    return ranges


def _ensure_dsh_connector_row(path: Path, item: Any) -> dict[str, Any]:
    if (
        not isinstance(item, dict)
        or item.get("name") != DSH_MANAGER_SERVER_MODULE
        or not isinstance(item.get("config"), dict)
    ):
        raise _MCPError(
            f"{path} 中已存在 id 为 {DSH_CONNECTOR_ID} 的条目，但它不是由 "
            f"{DSH_MANAGER_SERVER_MODULE} 管理的 QualiQuery 连接器行（name/config 结构不符）；"
            "未修改文件"
        )
    return item


def _validated_dsh_text(path: Path, new_text: str, expected: list[Any]) -> str:
    try:
        actual = yaml.safe_load(new_text)
    except yaml.YAMLError as exc:
        raise _MCPError(f"改写 {path} 后的 YAML 校验失败（原文件未修改）：{exc}") from exc
    if actual is None:
        actual = []
    if actual != expected:
        raise _MCPError(f"改写 {path} 后校验失败（其它内容未能完整保留），原文件未修改")
    return new_text


def _dsh_append_text(text: str, item_text: str) -> str:
    if not text:
        return item_text
    prefix = text if text.endswith("\n") else text + "\n"
    if prefix.strip() and not prefix.endswith("\n\n"):
        prefix += "\n"
    return prefix + item_text


def _dsh_connector_wrapper(item: Mapping[str, Any]) -> dict[str, Any]:
    """DSH ConfigEditor.insert 要求的顶层 patch 项：``- insert: [row, ...]``。"""
    return {"insert": [item]}


def _dsh_connector_locations(items: Sequence[Any]) -> list[tuple[str, int, int | None]]:
    """找出所有 qualiquery connector 行：顶层 legacy direct 行或顶层 insert 序列里的行。"""
    locations: list[tuple[str, int, int | None]] = []
    for top_index, top in enumerate(items):
        if not isinstance(top, Mapping):
            continue
        if top.get("id") == DSH_CONNECTOR_ID:
            locations.append(("direct", top_index, None))
        insert = top.get("insert")
        if isinstance(insert, list):
            for inner_index, row in enumerate(insert):
                if isinstance(row, Mapping) and row.get("id") == DSH_CONNECTOR_ID:
                    locations.append(("insert", top_index, inner_index))
    return locations


def _dsh_token_replacement(
    path: Path,
    text: str,
    root: yaml.nodes.SequenceNode | None,
    *,
    top_index: int | None,
    replacement_text: str,
    expected: list[Any],
) -> tuple[str, list[Any]]:
    """替换（或删除）一个顶层 item；flow 风格则安全地整表重排。"""
    if root is not None and root.flow_style:
        if root.value and "#" in text:
            raise _MCPError(f"{path} 的顶层列表是 flow 风格且含注释，无法安全改写；未修改文件")
        return (_render_dsh_items(expected) if expected else "[]\n"), expected
    if top_index is None:
        return _dsh_append_text(text, replacement_text), expected
    if root is None:
        raise _MCPError(f"{path} 的顶层列表无法安全定位条目；未修改文件")
    ranges = _dsh_block_ranges(path, text, root)
    start, end = ranges[top_index]
    return text[:start] + replacement_text + text[end:], expected


def _dsh_install_text(
    path: Path,
    text: str,
    root: yaml.nodes.SequenceNode | None,
    loaded: list[Any],
    location: tuple[str, int, int | None] | None,
    item: dict[str, Any],
) -> tuple[str, list[Any]]:
    if location is None:
        wrapper = _dsh_connector_wrapper(item)
        expected = [*loaded, wrapper]
        if root is not None and root.flow_style:
            if not root.value:
                # 空 flow 列表 `[]`：只替换方括号本身，保留周边注释。
                start, end = root.start_mark.index, root.end_mark.index
                item_text = _render_dsh_items([wrapper])
                return text[:start] + item_text + text[end:], expected
            return _dsh_token_replacement(
                path, text, root, top_index=None, replacement_text="", expected=expected
            )
        return _dsh_token_replacement(
            path,
            text,
            root,
            top_index=None,
            replacement_text=_render_dsh_items([wrapper]),
            expected=expected,
        )

    kind, top_index, inner_index = location
    if kind == "direct":
        # legacy 直接顶层行：迁移为 `- insert:` 包装，放到原位置。
        _ensure_dsh_connector_row(path, loaded[top_index])
        wrapper = _dsh_connector_wrapper(item)
        expected = list(loaded)
        expected[top_index] = wrapper
        replacement_text = _render_dsh_items([wrapper])
    else:
        assert inner_index is not None
        wrapper_old = loaded[top_index]
        assert isinstance(wrapper_old, Mapping)
        insert_list = wrapper_old.get("insert")
        assert isinstance(insert_list, list)
        _ensure_dsh_connector_row(path, insert_list[inner_index])
        new_insert = list(insert_list)
        new_insert[inner_index] = item
        wrapper = dict(wrapper_old)
        wrapper["insert"] = new_insert
        expected = list(loaded)
        expected[top_index] = wrapper
        replacement_text = _render_dsh_items([wrapper])
    return _dsh_token_replacement(
        path,
        text,
        root,
        top_index=top_index,
        replacement_text=replacement_text,
        expected=expected,
    )


def _dsh_uninstall_text(
    path: Path,
    text: str,
    root: yaml.nodes.SequenceNode | None,
    loaded: list[Any],
    location: tuple[str, int, int | None],
) -> tuple[str, list[Any]]:
    kind, top_index, inner_index = location
    expected = list(loaded)
    if kind == "direct":
        _ensure_dsh_connector_row(path, loaded[top_index])
        expected.pop(top_index)
        replacement_text = ""
    else:
        assert inner_index is not None
        wrapper_old = loaded[top_index]
        assert isinstance(wrapper_old, Mapping)
        insert_list = wrapper_old.get("insert")
        assert isinstance(insert_list, list)
        _ensure_dsh_connector_row(path, insert_list[inner_index])
        if len(insert_list) == 1:
            # 只有我们的行：整个顶层 insert item 一并移除。
            expected.pop(top_index)
            replacement_text = ""
        else:
            remaining = [row for i, row in enumerate(insert_list) if i != inner_index]
            wrapper = dict(wrapper_old)
            wrapper["insert"] = remaining
            expected[top_index] = wrapper
            replacement_text = _render_dsh_items([wrapper])

    if root is not None and root.flow_style:
        if root.value and "#" in text:
            raise _MCPError(f"{path} 的顶层列表是 flow 风格且含注释，无法安全改写；未修改文件")
        return (_render_dsh_items(expected) if expected else "[]\n"), expected
    if root is None:
        raise _MCPError(f"{path} 的顶层列表无法安全定位条目；未修改文件")
    ranges = _dsh_block_ranges(path, text, root)
    start, end = ranges[top_index]
    new_text = text[:start] + replacement_text + text[end:]
    if not expected:
        # 移除后不应留下裸空文档/纯注释文档：显式保留 `[]`，让 safe_load 得到空列表。
        if new_text and not new_text.endswith("\n"):
            new_text += "\n"
        if new_text.strip() and not new_text.endswith("\n\n"):
            new_text += "\n"
        new_text += "[]\n"
    return new_text, expected


def _install_dsh_config(
    path: Path,
    item: dict[str, Any],
    *,
    dry_run: bool,
    backup: bool,
) -> FileOp:
    original = _read_existing_bytes(path)
    if original is None:
        wrapper = _dsh_connector_wrapper(item)
        new_text = _validated_dsh_text(path, _render_dsh_items([wrapper]), [wrapper])
        return _commit_file(
            path,
            new_text.encode(TEXT_ENCODING),
            None,
            dry_run=dry_run,
            backup=backup,
        )
    text = _decode_dsh_patch(path, original)
    loaded, root = _load_dsh_patch(path, text)
    locations = _dsh_connector_locations(loaded)
    if len(locations) > 1:
        raise _MCPError(f"{path} 中存在多个 id 为 {DSH_CONNECTOR_ID} 的条目；未修改文件")
    location = locations[0] if locations else None
    if location is not None and location[0] == "insert":
        _, top_index, inner_index = location
        assert inner_index is not None
        wrapper_doc = loaded[top_index]
        existing = _ensure_dsh_connector_row(path, wrapper_doc["insert"][inner_index])
        if existing == item:
            return FileOp(path=path, action="unchanged", changed=False, existed=True)
    new_text, expected = _dsh_install_text(path, text, root, loaded, location, item)
    _validated_dsh_text(path, new_text, expected)
    new_bytes = new_text.encode(TEXT_ENCODING)
    if new_bytes == original:
        return FileOp(path=path, action="unchanged", changed=False, existed=True)
    return _commit_file(path, new_bytes, original, dry_run=dry_run, backup=backup)


def _uninstall_dsh_config(path: Path, *, dry_run: bool, backup: bool) -> FileOp:
    original = _read_existing_bytes(path)
    if original is None:
        return FileOp(path=path, action="not-present", changed=False, existed=False)
    text = _decode_dsh_patch(path, original)
    loaded, root = _load_dsh_patch(path, text)
    locations = _dsh_connector_locations(loaded)
    if not locations:
        return FileOp(path=path, action="not-present", changed=False, existed=True)
    if len(locations) > 1:
        raise _MCPError(f"{path} 中存在多个 id 为 {DSH_CONNECTOR_ID} 的条目；未修改文件")
    new_text, expected = _dsh_uninstall_text(path, text, root, loaded, locations[0])
    _validated_dsh_text(path, new_text, expected)
    new_bytes = new_text.encode(TEXT_ENCODING)
    return _commit_file(path, new_bytes, original, dry_run=dry_run, backup=backup)


# ---------------------------------------------------------------------------
# Skill 文件操作
# ---------------------------------------------------------------------------


def _install_skill_file(
    path: Path,
    canonical_bytes: bytes,
    *,
    dry_run: bool,
    backup: bool = True,
) -> FileOp:
    original = _read_existing_bytes(path)
    if original is not None and original == canonical_bytes:
        return FileOp(path=path, action="unchanged", changed=False, existed=True)
    return _commit_file(path, canonical_bytes, original, dry_run=dry_run, backup=backup)


def _uninstall_skill_file(path: Path, canonical_bytes: bytes, *, dry_run: bool) -> FileOp:
    current = _read_existing_bytes(path)
    if current is None:
        return FileOp(path=path, action="not-present", changed=False, existed=False)
    if current != canonical_bytes:
        return FileOp(path=path, action="kept-modified", changed=False, existed=True)
    if dry_run:
        return FileOp(path=path, action="would-remove", changed=True, existed=True)
    try:
        path.unlink()
    except OSError as exc:
        raise _MCPError(f"删除 Skill 文件失败 {path}：{exc}") from exc
    parent = path.parent
    if parent.name == SKILL_NAME and parent.parent.name == "skills":
        try:
            parent.rmdir()  # 只删空目录，绝不递归删除用户目录
        except OSError:
            pass
    return FileOp(path=path, action="removed", changed=True, written=True, existed=True)


# ---------------------------------------------------------------------------
# 结果组装
# ---------------------------------------------------------------------------


def _action_text(op: FileOp) -> str:
    verbs = {
        "created": "create",
        "updated": "update",
        "would-create": "would create",
        "would-update": "would update",
        "removed": "remove",
        "would-remove": "would remove",
    }
    return f"{verbs.get(op.action, op.action)}: {op.path}"


def _unknown_client_result(name: str, scope: str, dry_run: bool) -> dict[str, Any]:
    return {
        "client": name,
        "label": name,
        "scope": scope,
        "dry_run": dry_run,
        "ok": False,
        "status": "error",
        "changed": False,
        "error": f"未知客户端：{name}；支持：{', '.join(CLIENT_NAMES)}、auto、all",
        "config_path": None,
        "skill_path": None,
        "backup_path": None,
        "skill_backup_path": None,
        "actions": [],
        "mcp": None,
        "skill": None,
    }


def _unsupported_result(spec: ClientSpec, scope: str, dry_run: bool) -> dict[str, Any]:
    return {
        "client": spec.name,
        "label": spec.label,
        "scope": scope,
        "dry_run": dry_run,
        "ok": False,
        "status": "unsupported",
        "changed": False,
        "error": (
            f"{spec.label} 仅支持用户级（user）配置，不支持项目级（project）；"
            "请改用 --scope user，或去掉该客户端。"
        ),
        "config_path": None,
        "skill_path": None,
        "backup_path": None,
        "skill_backup_path": None,
        "actions": [],
        "mcp": None,
        "skill": None,
    }


def _error_result(
    spec: ClientSpec,
    scope: str,
    dry_run: bool,
    error: object,
    *,
    config_path: Path | None = None,
    skill_path: Path | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "client": spec.name,
        "label": spec.label,
        "scope": scope,
        "dry_run": dry_run,
        "ok": False,
        "status": "error",
        "changed": False,
        "error": str(error),
        "config_path": str(config_path) if config_path is not None else None,
        "skill_path": str(skill_path) if skill_path is not None else None,
        "backup_path": None,
        "skill_backup_path": None,
        "actions": [],
        "mcp": None,
        "skill": None,
    }
    return result


def _assemble_install_result(
    spec: ClientSpec,
    scope: str,
    dry_run: bool,
    *,
    config_op: FileOp | None,
    skill_op: FileOp | None = None,
    skill_error: str | None = None,
    skill_dest: Path | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    all_ops: list[FileOp] = []
    if config_op is not None:
        all_ops.append(config_op)
    if skill_op is not None:
        all_ops.append(skill_op)
    changed_ops = [op for op in all_ops if op.changed]
    actions = [_action_text(op) for op in changed_ops]
    skill_changed = bool(skill_op and skill_op.changed)

    if skill_error is not None:
        status = "error"
    elif dry_run:
        status = "planned" if changed_ops else "unchanged"
    elif not changed_ops:
        status = "unchanged"
    elif any(op.action == "created" for op in changed_ops):
        status = "installed"
    else:
        status = "updated"

    ok = skill_error is None
    result: dict[str, Any] = {
        "client": spec.name,
        "label": spec.label,
        "scope": scope,
        "dry_run": dry_run,
        "ok": ok,
        "status": status,
        "changed": bool(changed_ops),
        "error": skill_error,
        "config_path": None,
        "skill_path": str(skill_dest) if skill_dest is not None else None,
        "backup_path": None,
        "skill_backup_path": None,
        "actions": actions,
        "mcp": None,
        "skill": None,
    }
    if config_op is not None:
        result["config_path"] = str(config_op.path)
        result["backup_path"] = str(config_op.backup_path) if config_op.backup_path is not None else None
        result["mcp"] = {
            "path": str(config_op.path),
            "action": config_op.action,
            "changed": config_op.changed,
            "backup_path": result["backup_path"],
        }
    if skill_op is not None:
        result["skill_backup_path"] = str(skill_op.backup_path) if skill_op.backup_path is not None else None
        result["skill"] = {
            "path": str(skill_op.path),
            "action": skill_op.action,
            "changed": skill_changed,
            "backup_path": result["skill_backup_path"],
        }
    elif skill_error is not None and skill_dest is not None:
        result["skill"] = {
            "path": str(skill_dest),
            "action": "error",
            "changed": False,
            "backup_path": None,
        }
    if extra:
        result.update(extra)
    return result


def _assemble_uninstall_result(
    spec: ClientSpec,
    scope: str,
    dry_run: bool,
    *,
    config_op: FileOp | None = None,
    skill_op: FileOp | None = None,
    skill_error: str | None = None,
    skill_dest: Path | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    all_ops: list[FileOp] = []
    if config_op is not None:
        all_ops.append(config_op)
    if skill_op is not None:
        all_ops.append(skill_op)
    changed_ops = [op for op in all_ops if op.changed]
    actions = [_action_text(op) for op in changed_ops]

    if skill_error is not None:
        status = "error"
    elif dry_run:
        status = "would-uninstall" if changed_ops else "not-installed"
    else:
        status = "uninstalled" if changed_ops else "not-installed"

    result: dict[str, Any] = {
        "client": spec.name,
        "label": spec.label,
        "scope": scope,
        "dry_run": dry_run,
        "ok": skill_error is None,
        "status": status,
        "changed": bool(changed_ops),
        "error": skill_error,
        "config_path": None,
        "skill_path": str(skill_dest) if skill_dest is not None else None,
        "backup_path": None,
        "skill_backup_path": None,
        "actions": actions,
        "mcp": None,
        "skill": None,
    }
    if config_op is not None:
        result["config_path"] = str(config_op.path)
        backup = str(config_op.backup_path) if config_op.backup_path is not None else None
        result["backup_path"] = backup
        result["mcp"] = {
            "path": str(config_op.path),
            "action": config_op.action,
            "changed": config_op.changed,
            "backup_path": backup,
        }
    if skill_op is not None:
        result["skill_backup_path"] = str(skill_op.backup_path) if skill_op.backup_path is not None else None
        result["skill"] = {
            "path": str(skill_op.path),
            "action": skill_op.action,
            "changed": skill_op.changed,
            "backup_path": result["skill_backup_path"],
        }
    elif skill_error is not None and skill_dest is not None:
        result["skill"] = {
            "path": str(skill_dest),
            "action": "error",
            "changed": False,
            "backup_path": None,
        }
    if extra:
        result.update(extra)
    return result


# ---------------------------------------------------------------------------
# 各客户端安装/卸载流程
# ---------------------------------------------------------------------------


def _install_json_client(
    spec: ClientSpec,
    *,
    scope: str,
    home: Path,
    project_root: Path,
    data_dir: Path,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    install_skill: bool,
    force: bool,
    backup: bool,
    env: Mapping[str, str],
    platform: str | None,
) -> dict[str, Any]:
    config_path = client_config_path(
        spec.name, scope, home=home, project_root=project_root, env=env, platform=platform
    )
    assert config_path is not None
    entry = _server_entry_for(spec, data_dir)
    skill_dest: Path | None = None
    if install_skill and spec.skill_layout is not None:
        skill_dest = client_skill_path(spec.name, scope, home=home, project_root=project_root)
        assert skill_dest is not None
        if canonical_bytes is None:
            return _error_result(
                spec,
                scope,
                dry_run,
                canonical_error or "无法读取包内 Skill 文件",
                config_path=config_path,
                skill_path=skill_dest,
            )
    try:
        config_op = _install_json_config(
            config_path, entry, dry_run=dry_run, force=force, backup=backup
        )
    except (_MCPError, OSError) as exc:
        return _error_result(spec, scope, dry_run, exc, config_path=config_path, skill_path=skill_dest)
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        assert canonical_bytes is not None
        try:
            skill_op = _install_skill_file(skill_dest, canonical_bytes, dry_run=dry_run, backup=backup)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    return _assemble_install_result(
        spec,
        scope,
        dry_run,
        config_op=config_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
    )


def _install_toml_client(
    spec: ClientSpec,
    *,
    scope: str,
    home: Path,
    project_root: Path,
    data_dir: Path,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    install_skill: bool,
    force: bool,
    backup: bool,
    env: Mapping[str, str],
    platform: str | None,
) -> dict[str, Any]:
    config_path = client_config_path(
        spec.name, scope, home=home, project_root=project_root, env=env, platform=platform
    )
    assert config_path is not None
    entry = _server_entry_for(spec, data_dir)
    skill_dest: Path | None = None
    if install_skill and spec.skill_layout is not None:
        skill_dest = client_skill_path(spec.name, scope, home=home, project_root=project_root)
        assert skill_dest is not None
        if canonical_bytes is None:
            return _error_result(
                spec,
                scope,
                dry_run,
                canonical_error or "无法读取包内 Skill 文件",
                config_path=config_path,
                skill_path=skill_dest,
            )
    try:
        config_op = _install_toml_config(
            config_path, entry, dry_run=dry_run, force=force, backup=backup
        )
    except (_MCPError, OSError) as exc:
        return _error_result(spec, scope, dry_run, exc, config_path=config_path, skill_path=skill_dest)
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        assert canonical_bytes is not None
        try:
            skill_op = _install_skill_file(skill_dest, canonical_bytes, dry_run=dry_run, backup=backup)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    return _assemble_install_result(
        spec,
        scope,
        dry_run,
        config_op=config_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
    )


def _install_dsh_client(
    spec: ClientSpec,
    *,
    scope: str,
    home: Path,
    project_root: Path,
    data_dir: Path,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    install_skill: bool,
    backup: bool,
    env: Mapping[str, str],
    platform: str | None,
) -> dict[str, Any]:
    patch_path = dsh_profile_patch_path(home, env)
    skill_dest: Path | None = None
    if install_skill and spec.skill_layout is not None:
        skill_dest = client_skill_path(spec.name, scope, home=home, project_root=project_root)
        assert skill_dest is not None
        if canonical_bytes is None:
            return _error_result(
                spec,
                scope,
                dry_run,
                canonical_error or "无法读取包内 Skill 文件",
                config_path=patch_path,
                skill_path=skill_dest,
            )
    item = build_dsh_connector_item(data_dir)
    try:
        config_op = _install_dsh_config(patch_path, item, dry_run=dry_run, backup=backup)
    except (_MCPError, OSError) as exc:
        return _error_result(spec, scope, dry_run, exc, config_path=patch_path, skill_path=skill_dest)
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        assert canonical_bytes is not None
        try:
            skill_op = _install_skill_file(skill_dest, canonical_bytes, dry_run=dry_run, backup=backup)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    extra = {
        "connector_id": DSH_CONNECTOR_ID,
        "next_step": DSH_NEXT_STEP_TEMPLATE.format(
            patch_path=patch_path,
            url=item["config"]["url"],
        ),
        "note": DSH_CONNECTOR_NOTE,
    }
    return _assemble_install_result(
        spec,
        scope,
        dry_run,
        config_op=config_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
        extra=extra,
    )


def _uninstall_json_client(
    spec: ClientSpec,
    *,
    scope: str,
    home: Path,
    project_root: Path,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    remove_skill: bool,
    backup: bool,
    env: Mapping[str, str],
    platform: str | None,
) -> dict[str, Any]:
    config_path = client_config_path(
        spec.name, scope, home=home, project_root=project_root, env=env, platform=platform
    )
    assert config_path is not None
    skill_dest: Path | None = None
    if remove_skill and spec.skill_layout is not None:
        skill_dest = client_skill_path(spec.name, scope, home=home, project_root=project_root)
        assert skill_dest is not None
        if canonical_bytes is None:
            return _error_result(
                spec,
                scope,
                dry_run,
                canonical_error or "无法读取包内 Skill 文件",
                config_path=config_path,
                skill_path=skill_dest,
            )
    try:
        config_op = _uninstall_json_config(config_path, dry_run=dry_run, backup=backup)
    except (_MCPError, OSError) as exc:
        return _error_result(spec, scope, dry_run, exc, config_path=config_path, skill_path=skill_dest)
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        assert canonical_bytes is not None
        try:
            skill_op = _uninstall_skill_file(skill_dest, canonical_bytes, dry_run=dry_run)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    return _assemble_uninstall_result(
        spec,
        scope,
        dry_run,
        config_op=config_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
    )


def _uninstall_toml_client(
    spec: ClientSpec,
    *,
    scope: str,
    home: Path,
    project_root: Path,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    remove_skill: bool,
    backup: bool,
    env: Mapping[str, str],
    platform: str | None,
) -> dict[str, Any]:
    config_path = client_config_path(
        spec.name, scope, home=home, project_root=project_root, env=env, platform=platform
    )
    assert config_path is not None
    skill_dest: Path | None = None
    if remove_skill and spec.skill_layout is not None:
        skill_dest = client_skill_path(spec.name, scope, home=home, project_root=project_root)
        assert skill_dest is not None
        if canonical_bytes is None:
            return _error_result(
                spec,
                scope,
                dry_run,
                canonical_error or "无法读取包内 Skill 文件",
                config_path=config_path,
                skill_path=skill_dest,
            )
    try:
        config_op = _uninstall_toml_config(config_path, dry_run=dry_run, backup=backup)
    except (_MCPError, OSError) as exc:
        return _error_result(spec, scope, dry_run, exc, config_path=config_path, skill_path=skill_dest)
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        assert canonical_bytes is not None
        try:
            skill_op = _uninstall_skill_file(skill_dest, canonical_bytes, dry_run=dry_run)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    return _assemble_uninstall_result(
        spec,
        scope,
        dry_run,
        config_op=config_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
    )


def _uninstall_dsh_client(
    spec: ClientSpec,
    *,
    scope: str,
    home: Path,
    project_root: Path,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    remove_skill: bool,
    backup: bool,
    env: Mapping[str, str],
    platform: str | None,
) -> dict[str, Any]:
    patch_path = dsh_profile_patch_path(home, env)
    skill_dest: Path | None = None
    if remove_skill and spec.skill_layout is not None:
        skill_dest = client_skill_path(spec.name, scope, home=home, project_root=project_root)
        assert skill_dest is not None
        if canonical_bytes is None:
            return _error_result(
                spec,
                scope,
                dry_run,
                canonical_error or "无法读取包内 Skill 文件",
                config_path=patch_path,
                skill_path=skill_dest,
            )
    try:
        config_op = _uninstall_dsh_config(patch_path, dry_run=dry_run, backup=backup)
    except (_MCPError, OSError) as exc:
        return _error_result(spec, scope, dry_run, exc, config_path=patch_path, skill_path=skill_dest)
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        assert canonical_bytes is not None
        try:
            skill_op = _uninstall_skill_file(skill_dest, canonical_bytes, dry_run=dry_run)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    return _assemble_uninstall_result(
        spec,
        scope,
        dry_run,
        config_op=config_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
        extra={"connector_id": DSH_CONNECTOR_ID},
    )


def _load_canonical_skill() -> tuple[bytes | None, str | None]:
    path = canonical_skill_path()
    try:
        return path.read_bytes(), None
    except OSError as exc:
        return None, f"无法读取包内 Skill（{path}）：{exc}"


# ---------------------------------------------------------------------------
# 公共 API
# ---------------------------------------------------------------------------


def install_clients(
    clients: Sequence[str],
    *,
    scope: str,
    home: Path | str,
    project_root: Path | str,
    data_dir: Path | str,
    dry_run: bool = False,
    install_skill: bool = True,
    force: bool = False,
    user_data_root: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    backup: bool = True,
) -> list[dict[str, Any]]:
    """安装 MCP 配置（以及可选的 Skill），返回每个客户端的结果。

    DSH 写官方 MCP Connector（profile 的 ``cordis.patch.yml``），不再生成插件 bundle；
    ``user_data_root`` 仅为兼容旧调用保留，当前不再使用。
    ``env`` 用于读取 ``%APPDATA%``、``DSH_PROFILE_DIR``、``DSH_HOME`` 等路径。
    """
    _validate_scope(scope)
    home_path = _absolute_path(home)
    project_path = _absolute_path(project_root)
    data_path = _absolute_path(data_dir)
    env_map = os.environ if env is None else env

    canonical_bytes: bytes | None = None
    canonical_error: str | None = None
    if install_skill:
        canonical_bytes, canonical_error = _load_canonical_skill()

    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_name in clients:
        name = str(raw_name).strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        spec = _CLIENTS_BY_NAME.get(name)
        if spec is None:
            results.append(_unknown_client_result(str(raw_name), scope, dry_run))
            continue
        if scope not in spec.scopes:
            results.append(_unsupported_result(spec, scope, dry_run))
            continue
        if spec.kind == "json":
            result = _install_json_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                data_dir=data_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                install_skill=install_skill,
                force=force,
                backup=backup,
                env=env_map,
                platform=platform,
            )
        elif spec.kind == "toml":
            result = _install_toml_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                data_dir=data_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                install_skill=install_skill,
                force=force,
                backup=backup,
                env=env_map,
                platform=platform,
            )
        else:
            result = _install_dsh_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                data_dir=data_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                install_skill=install_skill,
                backup=backup,
                env=env_map,
                platform=platform,
            )
        results.append(result)
    return results


def uninstall_clients(
    clients: Sequence[str],
    *,
    scope: str,
    home: Path | str,
    project_root: Path | str,
    data_dir: Path | str,
    dry_run: bool = False,
    remove_skill: bool = True,
    user_data_root: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    backup: bool = True,
) -> list[dict[str, Any]]:
    """移除 qualiquery MCP 配置（DSH 为 profile patch 中的 connector 行）与包内一致的 Skill。

    旧版本生成的 DSH 插件 bundle 目录不归本命令管理，不会被删除。
    """
    _validate_scope(scope)
    home_path = _absolute_path(home)
    project_path = _absolute_path(project_root)
    env_map = os.environ if env is None else env

    canonical_bytes: bytes | None = None
    canonical_error: str | None = None
    if remove_skill:
        canonical_bytes, canonical_error = _load_canonical_skill()

    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_name in clients:
        name = str(raw_name).strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        spec = _CLIENTS_BY_NAME.get(name)
        if spec is None:
            results.append(_unknown_client_result(str(raw_name), scope, dry_run))
            continue
        if scope not in spec.scopes:
            results.append(_unsupported_result(spec, scope, dry_run))
            continue
        if spec.kind == "json":
            result = _uninstall_json_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                remove_skill=remove_skill,
                backup=backup,
                env=env_map,
                platform=platform,
            )
        elif spec.kind == "toml":
            result = _uninstall_toml_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                remove_skill=remove_skill,
                backup=backup,
                env=env_map,
                platform=platform,
            )
        else:
            result = _uninstall_dsh_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                remove_skill=remove_skill,
                backup=backup,
                env=env_map,
                platform=platform,
            )
        results.append(result)
    return results


# ---------------------------------------------------------------------------
# 客户端探测
# ---------------------------------------------------------------------------


def detect_clients(
    home: Path | str | None = None,
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> list[str]:
    """按 home 下的目录/配置文件探测已安装客户端（不做 PATH / 进程探测）。

    ``env`` 省略时只按 home 推导平台目录（方便测试隔离）；显式传入时额外用于
    ``%APPDATA%``、``DSH_HOME`` 与 ``DSH_PROFILE_DIR``。
    """
    home_path = Path(home).expanduser() if home is not None else Path.home()
    env_map: Mapping[str, str] = env if env is not None else {}
    osname = _platform_name(platform)

    def exists(path: Path) -> bool:
        try:
            return path.exists()
        except OSError:
            return False

    def is_dir(path: Path) -> bool:
        try:
            return path.is_dir()
        except OSError:
            return False

    found: set[str] = set()
    if exists(home_path / ".claude.json") or is_dir(home_path / ".claude"):
        found.add("claude-code")
    if exists(home_path / ".codex"):
        found.add("codex")
    if exists(home_path / ".cursor"):
        found.add("cursor")
    if (
        exists(home_path / ".copilot")
        or is_dir(home_path / ".vscode")
        or is_dir(home_path / ".vscode-insiders")
        or is_dir(home_path / ".config" / "Code")
        or is_dir(home_path / "Library" / "Application Support" / "Code")
    ):
        found.add("vscode")
    if env is not None:
        appdata = _env_absolute_path(env_map, "APPDATA")
        if appdata is not None and is_dir(appdata / "Code"):
            found.add("vscode")
        copilot_home = _env_absolute_path(env_map, "COPILOT_HOME")
        if copilot_home is not None and (
            exists(copilot_home / "mcp-config.json") or is_dir(copilot_home)
        ):
            found.add("vscode")
        codex_home = _env_absolute_path(env_map, "CODEX_HOME")
        if codex_home is not None and exists(codex_home):
            found.add("codex")
    if exists(home_path / ".cline"):
        found.add("cline")
    desktop_config = client_config_path(
        "claude-desktop",
        _SCOPE_USER,
        home=home_path,
        project_root=home_path,
        env=env_map if env is not None else {},
        platform=osname,
    )
    if desktop_config is not None and (exists(desktop_config) or is_dir(desktop_config.parent)):
        found.add("claude-desktop")
    if exists(home_path / ".codeium"):
        found.add("windsurf")
    if exists(home_path / ".gemini"):
        found.add("gemini")
    if exists(home_path / ".dsh"):
        found.add("dsh")
    if env is not None:
        dsh_home = _env_absolute_path(env_map, "DSH_HOME")
        if dsh_home is not None and exists(dsh_home):
            found.add("dsh")
        dsh_profile_dir = _env_absolute_path(env_map, "DSH_PROFILE_DIR")
        if dsh_profile_dir is not None and exists(dsh_profile_dir):
            found.add("dsh")
    return [spec.name for spec in CLIENT_SPECS if spec.name in found]


# ---------------------------------------------------------------------------
# CLI 输出
# ---------------------------------------------------------------------------


_STATUS_LABELS = {
    "installed": "已安装",
    "updated": "已更新",
    "unchanged": "无变化",
    "planned": "计划写入",
    "uninstalled": "已卸载",
    "would-uninstall": "计划卸载",
    "not-installed": "未安装",
    "unsupported": "不支持",
    "error": "失败",
}

_ACTION_LABELS = {
    "created": "新建",
    "updated": "更新",
    "unchanged": "未变",
    "would-create": "将新建",
    "would-update": "将更新",
    "removed": "已移除",
    "would-remove": "将移除",
    "not-present": "不存在",
    "kept-modified": "保留（内容与包内不一致）",
    "error": "失败",
}


def format_report(
    results: Sequence[Mapping[str, Any]],
    *,
    scope: str,
    data_dir: Path,
    dry_run: bool,
    uninstall: bool = False,
) -> str:
    """把客户端结果列表渲染成面向人的中文摘要。"""
    mode = "卸载" if uninstall else "安装"
    suffix = "（dry-run：只展示计划，不写入任何文件）" if dry_run else ""
    lines = [f"QualiQuery MCP {mode} | scope={scope} | data_dir={data_dir}{suffix}"]
    if not results:
        lines.append("  未检测到已安装的客户端；可用 --all 或 --client <name> 指定。")
        return "\n".join(lines)
    for result in results:
        name = str(result.get("client", "?"))
        label = str(result.get("label", name))
        status = str(result.get("status", ""))
        head = f"[{_STATUS_LABELS.get(status, status)}] {label} ({name})"
        if not result.get("ok", False):
            error = result.get("error") or "未知错误"
            lines.append(f"{head}: {error}")
            continue
        parts: list[str] = []
        mcp = result.get("mcp")
        if isinstance(mcp, Mapping):
            action = _ACTION_LABELS.get(str(mcp.get("action", "")), str(mcp.get("action", "")))
            parts.append(f"配置: {mcp.get('path')}（{action}）")
        skill = result.get("skill")
        if isinstance(skill, Mapping):
            action = _ACTION_LABELS.get(str(skill.get("action", "")), str(skill.get("action", "")))
            parts.append(f"Skill: {skill.get('path')}（{action}）")
        if not parts:
            parts.append(str(_STATUS_LABELS.get(status, status)))
        lines.append(f"{head}: " + "；".join(parts))
        if not dry_run:
            if result.get("backup_path"):
                lines.append(f"  备份: {result['backup_path']}")
            if result.get("skill_backup_path"):
                lines.append(f"  Skill 备份: {result['skill_backup_path']}")
        if name == "dsh" and result.get("next_step"):
            lines.append(f"  下一步: {result['next_step']}")
    ok_count = sum(1 for result in results if result.get("ok", False))
    failed_count = len(results) - ok_count
    if failed_count:
        lines.append(f"完成：{ok_count} 个成功，{failed_count} 个失败。")
    else:
        lines.append(f"完成：{ok_count} 个客户端处理成功。")
    if not dry_run and not uninstall and any(r.get("ok") and r.get("client") != "dsh" for r in results):
        lines.append("可运行 qualiquery mcp-doctor 离线检查本机 stdio 服务，再重启客户端并调用 quali_demo。")
    return "\n".join(lines)


def _format_client_list(
    detected: Sequence[str],
    *,
    data_dir: Path,
    dsh_patch_path: Path,
    as_json: bool,
) -> str:
    if as_json:
        payload = {
            "version": __version__,
            "supported": [
                {
                    "name": spec.name,
                    "label": spec.label,
                    "scopes": list(spec.scopes),
                    "skill": spec.skill_layout is not None,
                    "detected": spec.name in detected,
                }
                for spec in CLIENT_SPECS
            ],
            "detected": list(detected),
            "data_dir": str(data_dir),
            "dsh_patch_path": str(dsh_patch_path),
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)
    lines = ["QualiQuery 支持的 MCP 客户端："]
    for spec in CLIENT_SPECS:
        scopes = "/".join(spec.scopes)
        mark = "已检测到" if spec.name in detected else "未检测到"
        skill = "有 Skill" if spec.skill_layout is not None else "无 Skill"
        lines.append(f"  {spec.name:<15} {spec.label:<20} 作用域: {scopes:<13} {skill:<8} [{mark}]")
    lines.append("")
    lines.append("已检测到: " + (", ".join(detected) if detected else "（无）"))
    lines.append(f"数据目录: {data_dir}")
    lines.append(f"DSH connector 将写入: {dsh_patch_path}（DSH profile patch；仅 --client dsh / --all 时写入）")
    lines.append("用法: --client <name>（可重复或逗号分隔）| --all | 不指定时自动探测；--scope user|project")
    return "\n".join(lines)


def _format_unknown_client_message(invalid: Sequence[str]) -> str:
    return f"未知客户端：{', '.join(invalid)}；支持：{', '.join(CLIENT_NAMES)}、auto、all"


def main_from_args(
    args: Any,
    *,
    home: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> int:
    """``mcp-install`` 子命令入口；返回进程退出码（0 成功，1 有错误）。"""
    home_path = Path(home).expanduser() if home is not None else Path.home()
    env_map: Mapping[str, str] = os.environ if env is None else env
    scope = getattr(args, "scope", _SCOPE_USER) or _SCOPE_USER
    if scope not in _SCOPES:
        print(f"无效的 --scope：{scope}", file=sys.stderr)
        return 1
    dry_run = bool(getattr(args, "dry_run", False))
    as_json = bool(getattr(args, "json_output", False) or getattr(args, "json", False))
    uninstall = bool(getattr(args, "uninstall", False))
    install_skill = not bool(getattr(args, "no_skill", False))
    list_clients = bool(getattr(args, "list_clients", False))
    force = bool(getattr(args, "force", False))

    project_dir_arg = getattr(args, "project_dir", None)
    project_root = (
        _absolute_path(project_dir_arg) if project_dir_arg else _absolute_path(Path.cwd())
    )
    cli_data_dir = getattr(args, "data_dir", None)
    data_dir = resolve_data_dir(cli_data_dir, home=home_path, env=env_map)
    user_root = user_data_root(home=home_path, env=env_map, platform=platform)
    dsh_patch_path = dsh_profile_patch_path(home_path, env_map)
    detected = detect_clients(home_path, env=env_map, platform=platform)

    if list_clients:
        print(
            _format_client_list(
                detected, data_dir=data_dir, dsh_patch_path=dsh_patch_path, as_json=as_json
            )
        )
        return 0

    raw_values = getattr(args, "client", None) or []
    tokens: list[str] = []
    for item in raw_values:
        for part in str(item).split(","):
            part = part.strip()
            if part:
                tokens.append(part)
    want_all = bool(getattr(args, "install_all", False))
    if not raw_values and not want_all:
        tokens = ["auto"]

    explicit: list[str] = []
    use_auto = False
    use_all = want_all
    invalid: list[str] = ["空的 --client"] if raw_values and not tokens else []
    for token in tokens:
        lowered = token.lower()
        if lowered == "auto":
            use_auto = True
        elif lowered == "all":
            use_all = True
        elif lowered in _CLIENTS_BY_NAME:
            if lowered not in explicit:
                explicit.append(lowered)
        else:
            invalid.append(token)
    if invalid:
        message = _format_unknown_client_message(invalid)
        if as_json:
            print(json.dumps({"ok": False, "error": message}, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
        return 1

    if use_all:
        selected = [spec.name for spec in CLIENT_SPECS if scope in spec.scopes]
    else:
        auto_names: list[str] = []
        if use_auto:
            auto_names = [
                name
                for name in detected
                if name not in explicit and scope in _CLIENTS_BY_NAME[name].scopes
            ]
        selected = explicit + auto_names

    if selected and not uninstall and not dry_run and importlib.util.find_spec("mcp") is None:
        message = (
            "当前 Python 环境没有安装 mcp 依赖；生成的配置将无法启动 MCP server。"
            '请先执行 pip install -e ".[mcp]"（或 pip install "qualiquery[mcp]"）后重试。'
        )
        if as_json:
            print(json.dumps({"ok": False, "error": message}, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
        return 1

    if not selected:
        if as_json:
            payload = {
                "version": __version__,
                "command": "uninstall" if uninstall else "install",
                "scope": scope,
                "dry_run": dry_run,
                "data_dir": str(data_dir),
                "user_data_root": str(user_root),
                "project_root": str(project_root),
                "detected": detected,
                "ok": True,
                "clients": [],
                "message": "未检测到已安装的客户端；可用 --all 或 --client <name> 指定。",
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(
                format_report([], scope=scope, data_dir=data_dir, dry_run=dry_run, uninstall=uninstall)
            )
        return 0

    if uninstall:
        results = uninstall_clients(
            selected,
            scope=scope,
            home=home_path,
            project_root=project_root,
            data_dir=data_dir,
            dry_run=dry_run,
            remove_skill=install_skill,
            user_data_root=user_root,
            env=env_map,
            platform=platform,
        )
    else:
        results = install_clients(
            selected,
            scope=scope,
            home=home_path,
            project_root=project_root,
            data_dir=data_dir,
            dry_run=dry_run,
            install_skill=install_skill,
            force=force,
            user_data_root=user_root,
            env=env_map,
            platform=platform,
        )
    failed = [result for result in results if not result.get("ok", False)]
    exit_code = 1 if failed else 0
    if as_json:
        payload = {
            "version": __version__,
            "command": "uninstall" if uninstall else "install",
            "scope": scope,
            "dry_run": dry_run,
            "data_dir": str(data_dir),
            "user_data_root": str(user_root),
            "project_root": str(project_root),
            "dsh_patch_path": str(dsh_patch_path),
            "detected": detected,
            "ok": not failed,
            "clients": results,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(
            format_report(
                results, scope=scope, data_dir=data_dir, dry_run=dry_run, uninstall=uninstall
            )
        )
    return exit_code
