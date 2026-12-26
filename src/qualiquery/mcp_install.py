"""``qualiquery mcp-install`` 的实现：把 MCP server 与 Skill 写入各主流 AI 客户端。

设计约束：
- 只写目标配置文件本身；不改 DSH profile，不调用插件管理器。
- JSON / TOML 必须先成功解析并校验结构，再原子替换；解析失败或结构异常时绝不覆盖。
- 保留 JSON 顶层其它键与其它 ``mcpServers`` 条目；TOML 保留其它表、键与注释。
- 改动前把原文件备份为 ``<name>.qualiquery.bak``；内容不变时不重写、不产生备份。
- 所有配置与 bundle 文件都先写同目录临时文件，再用 ``os.replace`` 原子落盘。
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import stat
import sys
import sysconfig
import tempfile
import time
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

DSH_BUNDLE_DIRNAME = "qualiquery-dsh"
DSH_BUNDLE_PACKAGE = "qualiquery-dsh-bundle"
DSH_NEXT_STEP_TEMPLATE = (
    "DSH → 插件 → 添加插件 → 粘贴此目录 → 安装 → 立即启用"
    "（bundle 目录：{bundle_dir}）；或让 agent 用 plugin_manager install_bundle 安装此目录。"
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
    module_dir = _absolute_path(module_path).parent
    checkout = find_source_checkout_root(module_dir)
    if checkout is not None:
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
    """返回客户端 MCP 配置文件路径；DSH 没有配置文件（走 bundle），返回 None。"""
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
        return None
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


def bundle_dir_for(data_dir: Path | str, user_data_root: Path | str | None = None) -> Path:
    """DSH 配置型 bundle 的输出目录。"""
    if user_data_root is not None:
        root = Path(user_data_root).expanduser()
    else:
        root = Path(data_dir).expanduser().parent
    return root / "dsh-bundle" / DSH_BUNDLE_DIRNAME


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
# 包内 Skill 与 DSH bundle 生成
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


def _skill_description(skill_bytes: bytes) -> str:
    try:
        text = skill_bytes.decode(TEXT_ENCODING)
    except UnicodeDecodeError as exc:
        raise ValueError(f"包内 SKILL.md 不是有效的 UTF-8：{exc}") from exc
    meta, _ = parse_skill_frontmatter(text)
    if meta.get("name") != SKILL_NAME:
        raise ValueError("包内 SKILL.md frontmatter 的 name 必须为 qualiquery")
    description = meta.get("description")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("包内 SKILL.md frontmatter 缺少 description")
    return description


def render_dsh_index_js(description: str) -> str:
    """DSH Host 插件：把 bundle 里的 SKILL.md 注册进 skills 服务。"""
    literal = json.dumps(description, ensure_ascii=False)
    literal = literal.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return "\n".join(
        [
            "import { readFileSync } from 'node:fs';",
            "",
            "export const name = 'qualiquery-skill';",
            "export const inject = ['skills'];",
            "",
            "export function apply(ctx) {",
            "  const raw = readFileSync(new URL('./assets/SKILL.md', import.meta.url), 'utf8');",
            "  const m = raw.match(/^---\\r?\\n[\\s\\S]*?\\r?\\n---\\r?\\n/);",
            "  const content = (m ? raw.slice(m[0].length) : raw).trim();",
            "  ctx.skills.register({",
            "    name: 'qualiquery',",
            f"    description: {literal},",
            "    content,",
            "    source: 'bundled',",
            "    invocation: { modelInvocable: true, userInvocable: true },",
            "  });",
            "}",
            "",
        ]
    )


def build_dsh_package_json() -> str:
    package = {
        "name": DSH_BUNDLE_PACKAGE,
        "version": __version__,
        "private": True,
        "type": "module",
        "main": "./index.js",
        "exports": {".": "./index.js", "./package.json": "./package.json"},
        "files": ["index.js", "cordis.patch.yml", "assets"],
        "dsh": {"bundle": {"patch": "./cordis.patch.yml"}},
    }
    return json.dumps(package, ensure_ascii=False, indent=2) + "\n"


def render_dsh_patch(data_dir: Path | str) -> str:
    """用 yaml.safe_dump 生成 cordis.patch.yml。"""
    data_path = _absolute_path(data_dir)
    command, args = _launcher_command()
    patch = [
        {
            "insert": [
                {
                    "id": "qualiquery-mcp",
                    "name": "@deepseek-ai/dsh-mcp-client",
                    "config": {
                        "serverName": SERVER_KEY,
                        "transport": "stdio",
                        "command": command,
                        "args": list(args),
                        "cwd": str(data_path),
                        "env": {"QUALIQUERY_HOME": str(data_path)},
                        "failOnStartupError": True,
                        "toolCallTimeoutMs": 190000,
                    },
                },
                {
                    "id": "qualiquery-skill",
                    "name": DSH_BUNDLE_PACKAGE,
                    "config": {},
                },
            ]
        }
    ]
    return yaml.safe_dump(
        patch,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=4096,
    )


DSH_BUNDLE_FILE_ORDER: tuple[str, ...] = ("package.json", "cordis.patch.yml", "index.js", "assets/SKILL.md")


def build_dsh_bundle_files(data_dir: Path | str, skill_bytes: bytes) -> dict[str, bytes]:
    """生成 DSH bundle 的全部文件内容（相对路径 -> bytes）。"""
    description = _skill_description(skill_bytes)
    files = {
        "package.json": build_dsh_package_json().encode(TEXT_ENCODING),
        "cordis.patch.yml": render_dsh_patch(data_dir).encode(TEXT_ENCODING),
        "index.js": render_dsh_index_js(description).encode(TEXT_ENCODING),
        "assets/SKILL.md": skill_bytes,
    }
    return {name: files[name] for name in DSH_BUNDLE_FILE_ORDER}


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
    try:
        text = original.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _MCPError(f"{path} 不是有效的 UTF-8 JSON：{exc}；未修改文件") from exc
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _MCPError(
            f"{path} JSON 解析失败（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}；未修改文件"
        ) from exc
    if not isinstance(loaded, dict):
        raise _MCPError(f"{path} 顶层不是 JSON 对象；未修改文件")
    return loaded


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
            # 用户自己加的 timeout / disabled / autoApprove / 额外 env 保留；
            # command / args / type / env 由本安装器管理。
            merged = dict(existing)
            for key, value in entry.items():
                if key not in merged or key in ("type", "command", "args", "env"):
                    merged[key] = value
            existing_env = existing.get("env")
            new_env = entry.get("env")
            if isinstance(existing_env, dict) and isinstance(new_env, dict):
                env = dict(existing_env)
                env.update(new_env)
                merged["env"] = env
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
        # 保留用户在 Codex 条目里自己加的字段（如 startup_timeout_sec / enabled_tools）。
        merged = dict(existing)
        for key, value in entry.items():
            if key not in merged or key in ("command", "args", "env"):
                merged[key] = value
        existing_env = existing.get("env")
        new_env = entry.get("env")
        if isinstance(existing_env, dict) and isinstance(new_env, dict):
            env = dict(existing_env)
            env.update(new_env)
            merged["env"] = env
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
# Skill 与 DSH bundle 文件操作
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


def _install_bundle(
    bundle_dir: Path,
    files: Mapping[str, bytes],
    *,
    dry_run: bool,
    working_dir: Path | None = None,
) -> list[FileOp]:
    if bundle_dir.is_symlink() or bundle_dir.parent.is_symlink():
        raise _MCPError(f"{bundle_dir} 或其父目录是符号链接，拒绝写入 DSH bundle")
    if bundle_dir.exists() and not bundle_dir.is_dir():
        raise _MCPError(f"{bundle_dir} 已存在但不是目录，拒绝写入 DSH bundle")
    if bundle_dir.exists() and any(bundle_dir.iterdir()):
        package_path = bundle_dir / "package.json"
        try:
            package_doc = json.loads(package_path.read_text(encoding=TEXT_ENCODING))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _MCPError(
                f"{bundle_dir} 已有内容但不是可识别的 QualiQuery bundle，拒绝覆盖（{exc}）"
            ) from exc
        if not isinstance(package_doc, dict) or package_doc.get("name") != DSH_BUNDLE_PACKAGE:
            raise _MCPError(f"{bundle_dir} 已被其它程序占用，拒绝覆盖")
    unchanged: dict[str, FileOp] = {}
    planned: list[tuple[str, Path, bytes, bytes | None]] = []
    for relative, data in files.items():
        target = bundle_dir / relative
        ancestor = bundle_dir
        for part in Path(relative).parts[:-1]:
            ancestor = ancestor / part
            if ancestor.is_symlink():
                raise _MCPError(f"{ancestor} 是符号链接，拒绝写入 DSH bundle")
        if target.is_symlink():
            raise _MCPError(f"{target} 是符号链接，拒绝写入 DSH bundle")
        original = _read_existing_bytes(target)
        if original == data:
            unchanged[relative] = FileOp(path=target, action="unchanged", changed=False, existed=True)
        else:
            planned.append((relative, target, data, original))
    if planned and not dry_run and working_dir is not None:
        working_dir.mkdir(parents=True, exist_ok=True)
    changed_ops: dict[str, FileOp] = {}
    for relative, target, data, original in planned:
        changed_ops[relative] = _commit_file(target, data, original, dry_run=dry_run, backup=False)
    return [changed_ops.get(relative) or unchanged[relative] for relative in files]



def _uninstall_bundle(bundle_dir: Path, *, dry_run: bool) -> FileOp:
    try:
        exists = bundle_dir.exists() or bundle_dir.is_symlink()
    except OSError:
        exists = False
    if not exists:
        return FileOp(path=bundle_dir, action="not-present", changed=False, existed=False)
    if bundle_dir.is_symlink() or bundle_dir.parent.is_symlink() or not bundle_dir.is_dir():
        raise _MCPError(f"{bundle_dir} 或其父目录不是普通目录，拒绝删除 DSH bundle")
    if bundle_dir.name != DSH_BUNDLE_DIRNAME or bundle_dir.parent.name != "dsh-bundle":
        raise _MCPError(f"{bundle_dir} 的路径不像 QualiQuery 生成的 DSH bundle，拒绝删除")
    package_path = bundle_dir / "package.json"
    try:
        package = json.loads(package_path.read_text(encoding=TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _MCPError(
            f"拒绝删除：无法验证 {package_path} 是 QualiQuery 生成的 bundle（{exc}）"
        ) from exc
    if not isinstance(package, dict) or package.get("name") != DSH_BUNDLE_PACKAGE:
        raise _MCPError(f"拒绝删除：{bundle_dir} 的 package.json 不是 QualiQuery DSH bundle")
    if dry_run:
        return FileOp(path=bundle_dir, action="would-remove", changed=True, existed=True)
    # 不直接 rmtree（用户可能在该目录里加过文件）。改名为同目录下的可恢复副本；
    # 之后用户可人工检查并删除，原路径消失以便下次重新生成。
    user_root = bundle_dir.parent.parent
    removed_to = user_root / f"{DSH_BUNDLE_DIRNAME}.removed-{time.time_ns()}"
    while removed_to.exists() or removed_to.is_symlink():
        removed_to = user_root / f"{DSH_BUNDLE_DIRNAME}.removed-{time.time_ns()}"
    try:
        bundle_dir.rename(removed_to)
    except OSError as exc:
        raise _MCPError(f"移走 DSH bundle 失败 {bundle_dir}：{exc}") from exc
    try:
        bundle_dir.parent.rmdir()
    except OSError:
        pass
    return FileOp(path=removed_to, action="removed", changed=True, written=True, existed=True)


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


def _bundle_overall_action(ops: Sequence[FileOp], *, dry_run: bool) -> str:
    changed = [op for op in ops if op.changed]
    if not changed:
        return "unchanged"
    if dry_run:
        return "would-create" if all(op.action == "would-create" for op in changed) else "would-update"
    if any(op.action == "updated" for op in changed):
        return "updated"
    return "created"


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
    bundle_dir: Path | None = None,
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
    if bundle_dir is not None:
        result["bundle_dir"] = str(bundle_dir)
    return result


def _assemble_install_result(
    spec: ClientSpec,
    scope: str,
    dry_run: bool,
    *,
    config_op: FileOp | None,
    bundle_ops: Sequence[FileOp] = (),
    skill_op: FileOp | None = None,
    skill_error: str | None = None,
    skill_dest: Path | None = None,
    bundle_dir: Path | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    all_ops: list[FileOp] = []
    if config_op is not None:
        all_ops.append(config_op)
    all_ops.extend(bundle_ops)
    if skill_op is not None:
        all_ops.append(skill_op)
    changed_ops = [op for op in all_ops if op.changed]
    actions = [_action_text(op) for op in changed_ops]
    mcp_changed = bool(config_op and config_op.changed) or any(op.changed for op in bundle_ops)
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
    if bundle_ops and bundle_dir is not None:
        mcp_action = _bundle_overall_action(bundle_ops, dry_run=dry_run)
        result["config_path"] = str(bundle_dir / "cordis.patch.yml")
        result["mcp"] = {
            "path": str(bundle_dir),
            "action": mcp_action,
            "changed": mcp_changed,
            "backup_path": None,
        }
        result["bundle_dir"] = str(bundle_dir)
        result["bundle_files"] = [
            {
                "path": op.path.relative_to(bundle_dir).as_posix(),
                "action": op.action,
                "changed": op.changed,
            }
            for op in bundle_ops
        ]
    elif config_op is not None:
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
    bundle_op: FileOp | None = None,
    skill_op: FileOp | None = None,
    skill_error: str | None = None,
    skill_dest: Path | None = None,
    bundle_dir: Path | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    all_ops: list[FileOp] = []
    if bundle_op is not None:
        all_ops.append(bundle_op)
    elif config_op is not None:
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

    main_op = bundle_op if bundle_op is not None else config_op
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
    if bundle_dir is not None and bundle_op is not None:
        result["config_path"] = str(bundle_dir / "cordis.patch.yml")
        result["mcp"] = {
            "path": str(bundle_dir),
            "action": bundle_op.action,
            "changed": bundle_op.changed,
            "backup_path": None,
        }
        result["bundle_dir"] = str(bundle_dir)
    elif main_op is not None:
        result["config_path"] = str(main_op.path)
        backup = str(main_op.backup_path) if main_op.backup_path is not None else None
        result["backup_path"] = backup
        result["mcp"] = {
            "path": str(main_op.path),
            "action": main_op.action,
            "changed": main_op.changed,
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
    user_data_root: Path | None,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    install_skill: bool,
) -> dict[str, Any]:
    bundle_dir = bundle_dir_for(data_dir, user_data_root)
    patch_path = bundle_dir / "cordis.patch.yml"
    skill_dest = (
        client_skill_path(spec.name, scope, home=home, project_root=project_root)
        if install_skill
        else None
    )
    if canonical_bytes is None:
        return _error_result(
            spec,
            scope,
            dry_run,
            canonical_error or "无法读取包内 Skill 文件",
            config_path=patch_path,
            skill_path=skill_dest,
            bundle_dir=bundle_dir,
        )
    try:
        files = build_dsh_bundle_files(data_dir, canonical_bytes)
        bundle_ops = _install_bundle(bundle_dir, files, dry_run=dry_run, working_dir=data_dir)
    except (_MCPError, OSError, ValueError, UnicodeDecodeError, yaml.YAMLError) as exc:
        return _error_result(
            spec,
            scope,
            dry_run,
            exc,
            config_path=patch_path,
            skill_path=skill_dest,
            bundle_dir=bundle_dir,
        )
    skill_op: FileOp | None = None
    skill_error: str | None = None
    if skill_dest is not None:
        try:
            skill_op = _install_skill_file(skill_dest, canonical_bytes, dry_run=dry_run, backup=True)
        except (_MCPError, OSError) as exc:
            skill_error = str(exc)
    next_step = DSH_NEXT_STEP_TEMPLATE.format(bundle_dir=bundle_dir)
    extra = {
        "bundle_dir": str(bundle_dir),
        "next_step": next_step,
        "note": "仅生成配置型 bundle，未修改 DSH profile；请在 DSH 中安装并启用该 bundle。",
    }
    return _assemble_install_result(
        spec,
        scope,
        dry_run,
        config_op=None,
        bundle_ops=bundle_ops,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
        bundle_dir=bundle_dir,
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
    data_dir: Path,
    user_data_root: Path | None,
    canonical_bytes: bytes | None,
    canonical_error: str | None,
    dry_run: bool,
    remove_skill: bool,
) -> dict[str, Any]:
    bundle_dir = bundle_dir_for(data_dir, user_data_root)
    patch_path = bundle_dir / "cordis.patch.yml"
    skill_dest = (
        client_skill_path(spec.name, scope, home=home, project_root=project_root)
        if remove_skill
        else None
    )
    if skill_dest is not None and canonical_bytes is None:
        return _error_result(
            spec,
            scope,
            dry_run,
            canonical_error or "无法读取包内 Skill 文件",
            config_path=patch_path,
            skill_path=skill_dest,
            bundle_dir=bundle_dir,
        )
    try:
        bundle_op = _uninstall_bundle(bundle_dir, dry_run=dry_run)
    except (_MCPError, OSError) as exc:
        return _error_result(
            spec,
            scope,
            dry_run,
            exc,
            config_path=patch_path,
            skill_path=skill_dest,
            bundle_dir=bundle_dir,
        )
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
        bundle_op=bundle_op,
        skill_op=skill_op,
        skill_error=skill_error,
        skill_dest=skill_dest,
        bundle_dir=bundle_dir,
        extra={"bundle_dir": str(bundle_dir)},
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
    """安装 MCP 配置（以及可选的 Skill / DSH bundle），返回每个客户端的结果。

    ``user_data_root`` 只影响 DSH bundle 的父目录；省略时用 ``data_dir.parent``。
    ``env`` 仅用于读取 ``%APPDATA%`` 等平台路径（claude-desktop），不会写入配置。
    """
    _validate_scope(scope)
    home_path = _absolute_path(home)
    project_path = _absolute_path(project_root)
    data_path = _absolute_path(data_dir)
    env_map = os.environ if env is None else env
    root_path = _absolute_path(user_data_root) if user_data_root is not None else None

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
            # DSH bundle 始终需要包内 Skill 作为 assets/SKILL.md，即便 --no-skill。
            if canonical_bytes is None and not install_skill:
                canonical_bytes, canonical_error = _load_canonical_skill()
            result = _install_dsh_client(
                spec,
                scope=scope,
                home=home_path,
                project_root=project_path,
                data_dir=data_path,
                user_data_root=root_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                install_skill=install_skill,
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
    """移除 qualiquery MCP 配置、内容与包内一致的 Skill，以及生成的 DSH bundle。"""
    _validate_scope(scope)
    home_path = _absolute_path(home)
    project_path = _absolute_path(project_root)
    data_path = _absolute_path(data_dir)
    env_map = os.environ if env is None else env
    root_path = _absolute_path(user_data_root) if user_data_root is not None else None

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
                data_dir=data_path,
                user_data_root=root_path,
                canonical_bytes=canonical_bytes,
                canonical_error=canonical_error,
                dry_run=dry_run,
                remove_skill=remove_skill,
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
    ``%APPDATA%`` 与 ``DSH_HOME``。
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
        dsh_home = env_map.get("DSH_HOME", "").strip()
        if dsh_home:
            try:
                if Path(dsh_home).expanduser().exists():
                    found.add("dsh")
            except OSError:
                pass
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
            if name == "dsh" and result.get("bundle_dir"):
                lines.append(f"  bundle 目录: {result['bundle_dir']}")
            continue
        parts: list[str] = []
        mcp = result.get("mcp")
        if isinstance(mcp, Mapping):
            action = _ACTION_LABELS.get(str(mcp.get("action", "")), str(mcp.get("action", "")))
            if name == "dsh":
                parts.append(f"bundle: {result.get('bundle_dir')}（{action}）")
            else:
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
    return "\n".join(lines)


def _format_client_list(
    detected: Sequence[str],
    *,
    data_dir: Path,
    bundle_dir: Path,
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
            "dsh_bundle_dir": str(bundle_dir),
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
    lines.append(f"DSH bundle 将生成到: {bundle_dir}（仅 --client dsh / --all 时写入）")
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
    # DSH bundle 永远放用户数据根（而不是 --data-dir 的父目录）：可写、可预测，
    # 且不会因为 QUALIQUERY_HOME 指到桌面端数据目录而落到 %LOCALAPPDATA% 根。
    user_root = user_data_root(home=home_path, env=env_map, platform=platform)
    bundle_dir = bundle_dir_for(data_dir, user_root)
    detected = detect_clients(home_path, env=env_map, platform=platform)

    if list_clients:
        print(
            _format_client_list(
                detected, data_dir=data_dir, bundle_dir=bundle_dir, as_json=as_json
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
    if not tokens and not want_all:
        tokens = ["auto"]

    explicit: list[str] = []
    use_auto = False
    use_all = want_all
    invalid: list[str] = []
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

    if not uninstall and not dry_run and importlib.util.find_spec("mcp") is None:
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
            "dsh_bundle_dir": str(bundle_dir),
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
