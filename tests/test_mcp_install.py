"""`qualiquery mcp-install` 的契约测试（只在 tmp_path 中读写，不碰真实用户配置）。

覆盖：
- 包内 SKILL.md 与仓库真源一致、frontmatter 合法；
- 启动器选择与 env 生成；
- 全部 9 个客户端的 user/project 路径、JSON/TOML 格式与 Skill 路径；
- JSON 顶层键/其它 server 保留、TOML 其它表/键/注释保留；
- 幂等（第二次不重写、不备份）、备份文件内容；
- 损坏或非预期结构不覆盖原文件；
- DSH 走官方 MCP Connector：向 profile 的 cordis.patch.yml 写入/更新/移除连接器行，
  保留其它行与注释，不生成插件 bundle、不触碰 profile 的 package.json；
- dry-run 不创建任何文件；uninstall 与安全删除；
- detect_clients、_parse_args 与 main_from_args；
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from qualiquery import mcp_install

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALL_CLIENTS = list(mcp_install.CLIENT_NAMES)
PLATFORM = "windows"


@pytest.fixture
def no_console_script(monkeypatch):
    """让 build_server_entry 走 python -m qualiquery.main mcp 回退分支，结果可预期。"""
    monkeypatch.setattr(mcp_install, "_find_console_script", lambda: None)


def _install(clients, tmp_path, *, scope="user", **overrides):
    kwargs = {
        "scope": scope,
        "home": tmp_path / "home",
        "project_root": tmp_path / "project",
        "data_dir": tmp_path / "data",
        "env": {},
        "platform": PLATFORM,
    }
    kwargs.update(overrides)
    return mcp_install.install_clients(clients, **kwargs)


def _uninstall(clients, tmp_path, *, scope="user", **overrides):
    kwargs = {
        "scope": scope,
        "home": tmp_path / "home",
        "project_root": tmp_path / "project",
        "data_dir": tmp_path / "data",
        "env": {},
        "platform": PLATFORM,
    }
    kwargs.update(overrides)
    return mcp_install.uninstall_clients(clients, **kwargs)


def _main_parse(argv):
    from qualiquery.main import _parse_args

    return _parse_args(argv)


def _backup(path: Path) -> Path:
    return path.with_name(path.name + mcp_install.BACKUP_SUFFIX)


def _dsh_patch_path(home: Path) -> Path:
    return home / ".dsh" / "profiles" / "desktop" / "cordis.patch.yml"


# ---------------------------------------------------------------------------
# 包内 Skill 真源与启动器
# ---------------------------------------------------------------------------


def test_packaged_skill_matches_canonical_and_frontmatter():
    canonical = PROJECT_ROOT / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    packaged = PROJECT_ROOT / "src" / "qualiquery" / "skills" / "qualiquery" / "SKILL.md"
    assert canonical.is_file()
    assert packaged.is_file()
    assert packaged.read_bytes() == canonical.read_bytes()
    installed = mcp_install.canonical_skill_path().resolve()
    assert installed == Path(mcp_install.__file__).resolve().parent / "skills" / "qualiquery" / "SKILL.md"
    assert installed.read_bytes() == canonical.read_bytes()

    text = packaged.read_text(encoding="utf-8")
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    assert match is not None, "SKILL.md 缺少 YAML frontmatter"
    meta, body = mcp_install.parse_skill_frontmatter(text)
    assert meta["name"] == "qualiquery"
    description = meta["description"]
    assert isinstance(description, str)
    assert 0 < len(description) <= 1024
    assert body.strip(), "frontmatter 之后应有 Skill 正文"
    assert len(text) < 10000, "SKILL.md 过大（粗估应 <5000 tokens）"
    assert len(text.splitlines()) > 20


def test_build_server_entry_falls_back_to_python(tmp_path, no_console_script):
    data_dir = tmp_path / "data"
    entry = mcp_install.build_server_entry(data_dir)
    assert entry["command"] == sys.executable
    assert entry["args"] == ["-m", "qualiquery.main", "mcp"]
    assert "type" not in entry
    assert entry["env"] == {
        "QUALIQUERY_HOME": str(data_dir),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def test_build_server_entry_prefers_console_script_absolute_path(tmp_path, monkeypatch):
    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    script_name = mcp_install._console_script_candidates()[0]
    script = scripts / script_name
    script.write_text("", encoding="utf-8")
    monkeypatch.setattr(mcp_install, "_find_console_script", lambda: script)

    data_dir = tmp_path / "data"
    entry = mcp_install.build_server_entry(
        data_dir,
        include_type=True,
        extra={"disabled": False, "autoApprove": []},
    )
    assert entry["type"] == "stdio"
    assert entry["command"] == str(script)
    assert entry["args"] == ["mcp"]
    assert entry["disabled"] is False
    assert entry["autoApprove"] == []
    assert set(entry["env"]) == {"QUALIQUERY_HOME", "PYTHONUTF8", "PYTHONIOENCODING"}


def test_find_console_script_uses_sysconfig_scripts_dir(tmp_path, monkeypatch):
    scripts = tmp_path / "Scripts"
    monkeypatch.setattr(
        mcp_install.sysconfig,
        "get_path",
        lambda name: str(scripts) if name == "scripts" else None,
    )
    assert mcp_install._find_console_script() is None
    scripts.mkdir()
    candidate = scripts / mcp_install._console_script_candidates()[0]
    candidate.write_text("", encoding="utf-8")
    assert mcp_install._find_console_script() == candidate


def test_user_data_root_and_data_dir_resolution(tmp_path):
    home = tmp_path / "home"
    local_app_data = tmp_path / "LocalAppData"
    xdg = tmp_path / "xdg"

    assert mcp_install.user_data_root(home=home, env={}, platform="windows") == (
        home / "AppData" / "Local" / "QualiQuery"
    )
    assert mcp_install.user_data_root(
        home=home, env={"LOCALAPPDATA": str(local_app_data)}, platform="windows"
    ) == (local_app_data / "QualiQuery")
    assert mcp_install.user_data_root(home=home, env={}, platform="darwin") == (
        home / "Library" / "Application Support" / "QualiQuery"
    )
    assert mcp_install.user_data_root(home=home, env={}, platform="linux") == (
        home / ".local" / "share" / "QualiQuery"
    )
    assert mcp_install.user_data_root(
        home=home, env={"XDG_DATA_HOME": str(xdg)}, platform="linux"
    ) == (xdg / "QualiQuery")

    cli_data = tmp_path / "cli-data"
    env_data = tmp_path / "env-data"
    assert mcp_install.resolve_data_dir(
        str(cli_data), home=home, env={"QUALIQUERY_HOME": str(env_data)}
    ) == cli_data
    assert mcp_install.resolve_data_dir(
        None, home=home, env={"QUALIQUERY_HOME": str(env_data)}
    ) == env_data

    repo = tmp_path / "fake-repo"
    (repo / "src" / "qualiquery").mkdir(parents=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "qualiquery"\n', encoding="utf-8")
    module_file = repo / "src" / "qualiquery" / "mcp_install.py"
    assert mcp_install.find_source_checkout_root(repo / "src" / "qualiquery") == repo
    assert mcp_install.resolve_data_dir(None, home=home, env={}, module_file=module_file) == repo

    for package in (repo / ".venv/Lib/site-packages/qualiquery", repo / "dist/qualiquery-runtime/qualiquery"):
        package.mkdir(parents=True)
        assert mcp_install.resolve_data_dir(home=home, env={}, module_file=package / "mcp_install.py") == (
            mcp_install.user_data_root(home=home, env={}) / "mcp-home"
        )

    installed_module = tmp_path / "site-packages" / "qualiquery" / "mcp_install.py"
    installed_module.parent.mkdir(parents=True)
    assert mcp_install.resolve_data_dir(
        None, home=home, env={}, module_file=installed_module
    ) == (mcp_install.user_data_root(home=home, env={}) / "mcp-home")


# ---------------------------------------------------------------------------
# Claude Code：JSON 合并、Skill、备份、幂等、project scope
# ---------------------------------------------------------------------------


def test_claude_code_user_install_preserves_json_and_is_idempotent(
    tmp_path, monkeypatch, no_console_script
):
    home = tmp_path / "home"
    home.mkdir()
    project_root = tmp_path / "project"
    data_dir = tmp_path / "data"
    config = home / ".claude.json"
    skill = home / ".claude" / "skills" / "qualiquery" / "SKILL.md"
    original_doc = {
        "theme": "dark",
        "nested": {"keep": [1, 2, 3]},
        "mcpServers": {
            "other": {"command": "other-server", "args": ["x"], "env": {"A": "1"}},
        },
    }
    original_bytes = (json.dumps(original_doc, ensure_ascii=False, indent=4) + "\n").encode("utf-8")
    config.write_bytes(original_bytes)

    results = mcp_install.install_clients(
        ["claude-code"],
        scope="user",
        home=home,
        project_root=project_root,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    assert len(results) == 1
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["error"] is None
    assert result["client"] == "claude-code"
    assert result["status"] == "installed"
    assert result["changed"] is True
    assert result["config_path"] == str(config)
    assert result["skill_path"] == str(skill)
    backup = _backup(config)
    assert result["backup_path"] == str(backup)
    assert backup.read_bytes() == original_bytes

    canonical = mcp_install.canonical_skill_path().read_bytes()
    assert skill.read_bytes() == canonical

    doc = json.loads(config.read_text(encoding="utf-8"))
    assert doc["theme"] == "dark"
    assert doc["nested"] == {"keep": [1, 2, 3]}
    assert doc["mcpServers"]["other"] == original_doc["mcpServers"]["other"]
    expected_entry = mcp_install.build_server_entry(data_dir, include_type=True)
    assert doc["mcpServers"]["qualiquery"] == expected_entry
    assert doc["mcpServers"]["qualiquery"]["type"] == "stdio"
    assert doc["mcpServers"]["qualiquery"]["env"]["QUALIQUERY_HOME"] == str(data_dir)
    assert doc["mcpServers"]["qualiquery"]["env"]["PYTHONUTF8"] == "1"
    assert not list(home.rglob("*.tmp")), "原子写入不应遗留临时文件"

    first_bytes = config.read_bytes()
    first_skill_bytes = skill.read_bytes()

    def _fail_write(*_args, **_kwargs):
        raise AssertionError("幂等安装不应重写任何文件")

    monkeypatch.setattr(mcp_install, "_atomic_write_bytes", _fail_write)
    again = mcp_install.install_clients(
        ["claude-code"],
        scope="user",
        home=home,
        project_root=project_root,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    assert again[0]["ok"] is True
    assert again[0]["status"] == "unchanged"
    assert again[0]["changed"] is False
    assert again[0]["actions"] == []
    assert again[0]["backup_path"] is None
    assert again[0]["skill_backup_path"] is None
    assert config.read_bytes() == first_bytes
    assert skill.read_bytes() == first_skill_bytes
    assert backup.read_bytes() == original_bytes


def test_claude_code_project_scope(tmp_path, no_console_script):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    results = mcp_install.install_clients(
        ["claude-code"],
        scope="project",
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "installed"
    config = project / ".mcp.json"
    skill = project / ".claude" / "skills" / "qualiquery" / "SKILL.md"
    assert result["config_path"] == str(config)
    assert result["skill_path"] == str(skill)
    doc = json.loads(config.read_text(encoding="utf-8"))
    assert doc["mcpServers"]["qualiquery"] == mcp_install.build_server_entry(
        data_dir, include_type=True
    )
    assert skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()
    assert not (home / ".claude.json").exists()
    assert not (home / ".claude").exists()


@pytest.mark.parametrize(
    ("content", "needle"),
    [
        pytest.param(b"{not json", "JSON 解析失败", id="broken-json"),
        pytest.param(b'{"other": {"x": 1, "x": 2}}', "重复键", id="duplicate-nested-key"),
        pytest.param(b'{"other": NaN}', "非有限数值", id="nan"),
        pytest.param(b'{"other": 1e500}', "非有限数值", id="overflow"),
        pytest.param(b'{"mcpServers": {"qualiquery": {"env": []}}}', "--force", id="env-array"),
        pytest.param(b"[]\n", "顶层不是 JSON 对象", id="top-level-array"),
        pytest.param(b'{"mcpServers": []}\n', "mcpServers 不是 JSON 对象", id="servers-array"),
        pytest.param(b'{"mcpServers": null}\n', "mcpServers 不是 JSON 对象", id="servers-null"),
        pytest.param(b"\xff\xfe\x00", "UTF-8", id="invalid-utf8"),
    ],
)
def test_json_corrupt_or_unexpected_structure_is_not_overwritten(
    tmp_path, no_console_script, content, needle
):
    home = tmp_path / "home"
    config = home / ".claude.json"
    config.parent.mkdir(parents=True)
    config.write_bytes(content)

    results = _install(["claude-code"], tmp_path)
    result = results[0]
    assert result["ok"] is False
    assert result["status"] == "error"
    assert result["changed"] is False
    assert result["actions"] == []
    assert needle in result["error"]
    assert config.read_bytes() == content
    assert not _backup(config).exists()
    skill = home / ".claude" / "skills" / "qualiquery" / "SKILL.md"
    assert not skill.exists(), "配置解析失败时不应继续写该客户端的 Skill"


# ---------------------------------------------------------------------------
# Codex：TOML 段替换、注释保留、幂等、损坏/非标准结构不覆盖
# ---------------------------------------------------------------------------

CODEX_EXISTING = (
    "# 顶部注释必须保留\n"
    'model = "gpt-5"\n'
    'approval_policy = "on-request"\n'
    "\n"
    "[mcp_servers.other]\n"
    'command = "other-mcp"\n'
    'args = ["serve"]\n'
    "\n"
    "[profiles.fast]\n"
    'model = "o4-mini"\n'
    "\n"
    "[mcp_servers.qualiquery]\n"
    'command = "old-qualiquery"\n'
    'args = ["old"]\n'
    'env = { OLD = "1" }\n'
    "\n"
    "# 其它 server 的注释必须保留\n"
    "[mcp_servers.second]\n"
    'command = "second-mcp"\n'
)


def test_codex_toml_new_file_format(tmp_path, no_console_script):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    results = _install(["codex"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "installed"
    config = home / ".codex" / "config.toml"
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert result["config_path"] == str(config)
    assert result["skill_path"] == str(skill)
    assert result["backup_path"] is None
    assert not _backup(config).exists()
    assert config.read_text(encoding="utf-8").startswith("[mcp_servers.qualiquery]\n")
    doc = tomllib.loads(config.read_text(encoding="utf-8"))
    expected_entry = mcp_install.build_server_entry(data_dir)
    assert "type" not in expected_entry
    assert doc == {"mcp_servers": {"qualiquery": expected_entry}}
    assert doc["mcp_servers"]["qualiquery"]["env"]["QUALIQUERY_HOME"] == str(data_dir)
    assert skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()

    project_results = mcp_install.install_clients(
        ["codex"],
        scope="project",
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    project_result = project_results[0]
    assert project_result["ok"] is True, project_result.get("error")
    project_config = project / ".codex" / "config.toml"
    project_skill = project / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert project_result["config_path"] == str(project_config)
    assert project_result["skill_path"] == str(project_skill)
    assert tomllib.loads(project_config.read_text(encoding="utf-8")) == {
        "mcp_servers": {"qualiquery": expected_entry}
    }
    assert project_skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()


def test_codex_toml_replaces_block_preserves_other_content_and_is_idempotent(
    tmp_path, monkeypatch, no_console_script
):
    home = tmp_path / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    original_bytes = CODEX_EXISTING.encode("utf-8")
    config.write_bytes(original_bytes)
    data_dir = tmp_path / "data"

    results = _install(["codex"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["changed"] is True
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()
    backup = _backup(config)
    assert backup.read_bytes() == original_bytes

    text = config.read_text(encoding="utf-8")
    assert "# 顶部注释必须保留" in text
    assert "# 其它 server 的注释必须保留\n[mcp_servers.second]" in text
    assert 'command = "old-qualiquery"' not in text
    # 用户自定义的 env/字段要保留，只更新本安装器管理的 command/args/env 中的 QUALIQUERY_*。
    assert 'OLD = "1"' in text
    doc = tomllib.loads(text)
    expected_doc = tomllib.loads(CODEX_EXISTING)
    expected_entry = mcp_install.build_server_entry(data_dir)
    expected_entry["env"]["OLD"] = "1"
    expected_doc["mcp_servers"]["qualiquery"] = expected_entry
    assert doc == expected_doc
    assert doc["mcp_servers"]["other"] == {"command": "other-mcp", "args": ["serve"]}
    assert doc["mcp_servers"]["second"] == {"command": "second-mcp"}
    assert doc["profiles"]["fast"] == {"model": "o4-mini"}
    assert doc["model"] == "gpt-5"
    assert doc["approval_policy"] == "on-request"
    assert "QUALIQUERY_HOME = " in text

    first_bytes = config.read_bytes()

    def _fail_write(*_args, **_kwargs):
        raise AssertionError("幂等 TOML 安装不应重写文件")

    monkeypatch.setattr(mcp_install, "_atomic_write_bytes", _fail_write)
    again = _install(["codex"], tmp_path)
    assert again[0]["ok"] is True
    assert again[0]["status"] == "unchanged"
    assert again[0]["changed"] is False
    assert again[0]["actions"] == []
    assert again[0]["backup_path"] is None
    assert config.read_bytes() == first_bytes
    assert backup.read_bytes() == original_bytes


def test_codex_toml_preserves_multiline_string_containing_lookalike_header(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    original = (
        'instructions = """\n'
        "[mcp_servers.qualiquery]\n"
        "this is string content, not a real table\n"
        '"""\n'
        "\n"
        "[mcp_servers.qualiquery]\n"
        'command = "old"\n'
        'args = ["old"]\n'
    )
    config.write_text(original, encoding="utf-8")
    data_dir = tmp_path / "data"
    results = _install(["codex"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    doc = tomllib.loads(config.read_text(encoding="utf-8"))
    expected = tomllib.loads(original)
    expected["mcp_servers"]["qualiquery"] = mcp_install.build_server_entry(data_dir)
    assert doc == expected
    assert "[mcp_servers.qualiquery]\nthis is string content" in doc["instructions"]
    assert doc["mcp_servers"]["qualiquery"]["args"] == (
        mcp_install.build_server_entry(data_dir)["args"]
    )


@pytest.mark.parametrize(
    ("content", "needle"),
    [
        pytest.param(
            b'[mcp_servers.qualiquery\ncommand = "broken"\n',
            "TOML 解析失败",
            id="broken-toml",
        ),
        pytest.param(b'mcp_servers = "oops"\n', "不是 TOML 表", id="servers-not-table"),
        pytest.param(
            b'[mcp_servers]\nqualiquery = { command = "old", args = [] }\n',
            "非标准写法",
            id="inline-table-entry",
        ),
        pytest.param(
            b'[[mcp_servers.qualiquery]]\ncommand = "array-table"\n',
            "不是表",
            id="array-of-tables",
        ),
    ],
)
def test_codex_toml_refuses_corrupt_or_unexpected_structure(
    tmp_path, no_console_script, content, needle
):
    home = tmp_path / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_bytes(content)

    results = _install(["codex"], tmp_path)
    result = results[0]
    assert result["ok"] is False
    assert result["status"] == "error"
    assert result["changed"] is False
    assert result["actions"] == []
    assert needle in result["error"]
    assert config.read_bytes() == content
    assert not _backup(config).exists()
    assert not (home / ".agents" / "skills" / "qualiquery" / "SKILL.md").exists()


# ---------------------------------------------------------------------------
# 其余 JSON 客户端：路径、条目格式、保留与幂等（参数化）
# ---------------------------------------------------------------------------

CLIENT_PATH_CASES = [
    pytest.param(
        "cursor",
        "user",
        "home/.cursor/mcp.json",
        False,
        None,
        "home/.agents/skills/qualiquery/SKILL.md",
        id="cursor-user",
    ),
    pytest.param(
        "cursor",
        "project",
        "project/.cursor/mcp.json",
        False,
        None,
        "project/.agents/skills/qualiquery/SKILL.md",
        id="cursor-project",
    ),
    pytest.param(
        "vscode",
        "user",
        "home/.copilot/mcp-config.json",
        True,
        None,
        "home/.agents/skills/qualiquery/SKILL.md",
        id="vscode-user",
    ),
    pytest.param(
        "vscode",
        "project",
        "project/.mcp.json",
        True,
        None,
        "project/.agents/skills/qualiquery/SKILL.md",
        id="vscode-project",
    ),
    pytest.param(
        "cline",
        "user",
        "home/.cline/data/settings/cline_mcp_settings.json",
        False,
        {"disabled": False, "autoApprove": []},
        "home/.agents/skills/qualiquery/SKILL.md",
        id="cline-user",
    ),
    pytest.param(
        "claude-desktop",
        "user",
        "home/AppData/Roaming/Claude/claude_desktop_config.json",
        False,
        None,
        None,
        id="claude-desktop-user",
    ),
    pytest.param(
        "windsurf",
        "user",
        "home/.codeium/windsurf/mcp_config.json",
        False,
        None,
        "home/.agents/skills/qualiquery/SKILL.md",
        id="windsurf-user",
    ),
    pytest.param(
        "gemini",
        "user",
        "home/.gemini/settings.json",
        False,
        None,
        "home/.agents/skills/qualiquery/SKILL.md",
        id="gemini-user",
    ),
    pytest.param(
        "gemini",
        "project",
        "project/.gemini/settings.json",
        False,
        None,
        "project/.agents/skills/qualiquery/SKILL.md",
        id="gemini-project",
    ),
]


def _assert_entry_format(entry, *, data_dir, include_type, extra):
    expected = mcp_install.build_server_entry(
        data_dir, include_type=include_type, extra=extra or None
    )
    assert entry == expected
    if include_type:
        assert entry["type"] == "stdio"
    else:
        assert "type" not in entry
    assert entry["env"]["QUALIQUERY_HOME"] == str(data_dir)
    if extra:
        for key, value in extra.items():
            assert entry[key] == value


@pytest.mark.parametrize(
    ("client", "scope", "config_rel", "include_type", "extra", "skill_rel"),
    CLIENT_PATH_CASES,
)
def test_other_client_paths_formats_preserve_existing_and_are_idempotent(
    tmp_path, no_console_script, client, scope, config_rel, include_type, extra, skill_rel
):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    config = tmp_path / config_rel
    config.parent.mkdir(parents=True, exist_ok=True)
    original_doc = {
        "otherTopLevel": {"keep": True},
        "mcpServers": {"other": {"command": "other-mcp", "args": []}},
    }
    original_bytes = (
        json.dumps(original_doc, ensure_ascii=False, indent=4) + "\n"
    ).encode("utf-8")
    config.write_bytes(original_bytes)

    results = mcp_install.install_clients(
        [client],
        scope=scope,
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    assert len(results) == 1
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["client"] == client
    assert result["scope"] == scope
    assert result["changed"] is True
    assert result["config_path"] == str(config)
    assert result["backup_path"] == str(_backup(config))
    assert _backup(config).read_bytes() == original_bytes

    doc = json.loads(config.read_text(encoding="utf-8"))
    assert doc["otherTopLevel"] == {"keep": True}
    assert doc["mcpServers"]["other"] == original_doc["mcpServers"]["other"]
    _assert_entry_format(
        doc["mcpServers"]["qualiquery"],
        data_dir=data_dir,
        include_type=include_type,
        extra=extra,
    )

    expected_skill = tmp_path / skill_rel if skill_rel else None
    if expected_skill is not None:
        assert result["status"] == "installed"
        assert result["skill_path"] == str(expected_skill)
        assert expected_skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()
    else:
        assert result["status"] == "updated"
        assert result["skill_path"] is None
        assert result["skill"] is None
        assert not (home / ".agents").exists()
        assert not (home / ".claude").exists()
        assert not (project / ".agents").exists()

    first_bytes = config.read_bytes()
    again = mcp_install.install_clients(
        [client],
        scope=scope,
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    assert again[0]["ok"] is True
    assert again[0]["status"] == "unchanged"
    assert again[0]["changed"] is False
    assert again[0]["actions"] == []
    assert again[0]["backup_path"] is None
    assert config.read_bytes() == first_bytes


def test_claude_desktop_uses_appdata_env_and_never_installs_skill(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    appdata = tmp_path / "Roaming"
    data_dir = tmp_path / "data"
    results = mcp_install.install_clients(
        ["claude-desktop"],
        scope="user",
        home=home,
        project_root=tmp_path / "project",
        data_dir=data_dir,
        env={"APPDATA": str(appdata)},
        platform=PLATFORM,
    )
    result = results[0]
    assert result["ok"] is True, result.get("error")
    config = appdata / "Claude" / "claude_desktop_config.json"
    assert result["config_path"] == str(config)
    assert result["skill_path"] is None
    assert result["skill"] is None
    assert not home.exists()
    doc = json.loads(config.read_text(encoding="utf-8"))
    _assert_entry_format(
        doc["mcpServers"]["qualiquery"],
        data_dir=data_dir,
        include_type=False,
        extra=None,
    )


def test_client_config_path_platform_variants(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    appdata = tmp_path / "AppData"

    def config_path(client, *, env=None, platform="windows"):
        return mcp_install.client_config_path(
            client,
            "user",
            home=home,
            project_root=project,
            env=env if env is not None else {},
            platform=platform,
        )

    assert config_path("claude-desktop", env={"APPDATA": str(appdata)}, platform="windows") == (
        appdata / "Claude" / "claude_desktop_config.json"
    )
    assert config_path("claude-desktop", platform="windows") == (
        home / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json"
    )
    assert config_path("claude-desktop", platform="darwin") == (
        home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    )
    assert config_path("claude-desktop", platform="linux") == (
        home / ".config" / "Claude" / "claude_desktop_config.json"
    )
    assert config_path("claude-code", platform="linux") == home / ".claude.json"
    assert config_path("vscode", platform="darwin") == home / ".copilot" / "mcp-config.json"
    assert config_path("gemini", platform="linux") == home / ".gemini" / "settings.json"

    with pytest.raises(ValueError):
        mcp_install.client_config_path(
            "cline", "project", home=home, project_root=project, env={}, platform="windows"
        )
    with pytest.raises(ValueError):
        mcp_install.client_skill_path("windsurf", "project", home=home, project_root=project)


@pytest.mark.parametrize("client", ["cline", "windsurf", "claude-desktop"])
def test_user_only_clients_reject_project_scope(tmp_path, no_console_script, client):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    results = mcp_install.install_clients(
        [client],
        scope="project",
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    assert len(results) == 1
    result = results[0]
    assert result["ok"] is False
    assert result["status"] == "unsupported"
    assert result["changed"] is False
    assert result["actions"] == []
    assert "不支持" in result["error"]
    assert "project" in result["error"]
    assert not home.exists()
    assert not project.exists()
    assert not data_dir.exists()


def test_install_unknown_client_reports_error_and_continues(tmp_path, no_console_script):
    results = _install(["nope", "cursor"], tmp_path)
    assert len(results) == 2
    assert results[0]["client"] == "nope"
    assert results[0]["ok"] is False
    assert results[0]["status"] == "error"
    assert "未知客户端" in results[0]["error"]
    assert results[1]["client"] == "cursor"
    assert results[1]["ok"] is True
    assert (tmp_path / "home" / ".cursor" / "mcp.json").is_file()


def test_install_skill_backs_up_modified_existing_skill(tmp_path, no_console_script):
    home = tmp_path / "home"
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    custom_bytes = b"custom skill content\n"
    skill.write_bytes(custom_bytes)

    results = _install(["cursor"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["skill"]["action"] == "updated"
    assert result["skill"]["changed"] is True
    assert skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()
    backup = _backup(skill)
    assert result["skill_backup_path"] == str(backup)
    assert backup.read_bytes() == custom_bytes
    assert result["actions"]


def test_no_skill_installs_only_mcp_config(tmp_path, no_console_script):
    results = _install(["cursor"], tmp_path, install_skill=False)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "installed"
    assert result["skill_path"] is None
    assert result["skill"] is None
    assert (tmp_path / "home" / ".cursor" / "mcp.json").is_file()
    assert not (tmp_path / "home" / ".agents").exists()


# ---------------------------------------------------------------------------
# DSH：官方 MCP Connector（profile 的 cordis.patch.yml）
# ---------------------------------------------------------------------------

DSH_OTHER_ROWS = """# 用户顶部注释：必须保留
- id: mcp
  name: '@deepseek-ai/dsh-mcp-manager'
  config:
    servers:
      other:
        transport: stdio
        command: other-mcp
        args: []

# 注释 A：属于 mcp-server-other
- id: mcp-server-other
  name: '@deepseek-ai/dsh-mcp-manager/server'
  config:
    serverName: other
    transport: stdio
    command: other-mcp
    args:
      - serve

# 注释 C：属于 mcp-server-last
- id: mcp-server-last
  name: '@deepseek-ai/dsh-mcp-manager/server'
  config:
    serverName: last
    transport: stdio
    command: last-mcp
    args: [mcp]
"""

DSH_STALE_PATCH = """# 用户顶部注释：必须保留
- id: mcp
  name: '@deepseek-ai/dsh-mcp-manager'
  config:
    servers:
      other:
        transport: stdio
        command: other-mcp
        args: []

# 注释 A：属于 mcp-server-other
- id: mcp-server-other
  name: '@deepseek-ai/dsh-mcp-manager/server'
  config:
    serverName: other
    transport: stdio
    command: other-mcp
    args:
      - serve

# 注释 B：在 qualiquery 行之前
- id: mcp-server-qualiquery
  name: '@deepseek-ai/dsh-mcp-manager/server'
  config:
    serverName: qualiquery
    transport: stdio
    command: stale-command
    args: []
    toolCallTimeoutMs: 1000
# 注释 C：属于 mcp-server-last
- id: mcp-server-last
  name: '@deepseek-ai/dsh-mcp-manager/server'
  config:
    serverName: last
    transport: stdio
    command: last-mcp
    args: [mcp]
"""

DSH_SHARED_INSERT_PATCH = """# 顶部注释
- id: mcp
  name: '@deepseek-ai/dsh-mcp-manager'
  config:
    servers: {}
# 共享 insert 之前
- insert:
    - id: mcp-server-other
      name: '@deepseek-ai/dsh-mcp-manager/server'
      config:
        serverName: other
        transport: stdio
        command: other-mcp
        args: [serve]
    - id: mcp-server-qualiquery
      name: '@deepseek-ai/dsh-mcp-manager/server'
      config:
        serverName: qualiquery
        transport: stdio
        command: stale-command
        args: []
        toolCallTimeoutMs: 1000
    - id: mcp-server-third
      name: '@deepseek-ai/dsh-mcp-manager/server'
      config:
        serverName: third
        transport: stdio
        command: third-mcp
        args: []
# 尾部注释
- id: mcp-server-last
  name: '@deepseek-ai/dsh-mcp-manager/server'
  config:
    serverName: last
"""


def _assert_dsh_connector_row(row, *, data_dir):
    assert list(row) == ["id", "name", "config"]
    assert row["id"] == "mcp-server-qualiquery"
    assert row["name"] == "@deepseek-ai/dsh-mcp-manager/server"
    assert row["name"] != "@deepseek-ai/dsh-mcp-client"
    config = row["config"]
    assert set(config) == {
        "serverName",
        "transport",
        "url",
        "toolCallTimeoutMs",
    }
    assert "enabled" not in config, "ServerRowConfig 不接受 enabled"
    assert "name" not in config, "serverName 之外的 name 不应写进 config"
    assert config["serverName"] == "qualiquery"
    assert config["transport"] == "streamable-http"
    expected = mcp_install.build_dsh_connector_item(data_dir)
    assert config == expected["config"]
    assert "command" not in config and "env" not in config and "cwd" not in config
    assert config["toolCallTimeoutMs"] == 190000


def test_dsh_connector_item_defaults_to_loopback_http(tmp_path):
    data_dir = tmp_path / "data"
    item = mcp_install.build_dsh_connector_item(data_dir)
    assert item["config"] == {
        "serverName": "qualiquery",
        "transport": "streamable-http",
        "url": "http://127.0.0.1:16182/mcp",
        "toolCallTimeoutMs": 190000,
    }
    # 数据目录自己的 config.yml 端口优先；非法值回退默认端口。
    data_dir.mkdir()
    (data_dir / "config.yml").write_text("mcp:\n  port: 16200\n", encoding="utf-8")
    assert mcp_install.build_dsh_connector_item(data_dir)["config"]["url"] == "http://127.0.0.1:16200/mcp"
    (data_dir / "config.yml").write_text("mcp:\n  port: not-a-port\n", encoding="utf-8")
    assert mcp_install.build_dsh_connector_item(data_dir)["config"]["url"] == "http://127.0.0.1:16182/mcp"


def test_dsh_install_writes_connector_row_to_profile_patch_and_skill(
    tmp_path, monkeypatch, no_console_script
):
    home = tmp_path / "home"
    home.mkdir()
    dsh_root = home / ".dsh"
    profile_dir = dsh_root / "profiles" / "desktop"
    profile_dir.mkdir(parents=True)
    # 这些文件不是本命令负责的，安装不得改动或新建插件清单
    profile_package = profile_dir / "package.json"
    profile_package_bytes = (
        b'{"name": "dsh-profile", "dsh": {"profile": {"bundles": ["keep"]}}}\n'
    )
    profile_package.write_bytes(profile_package_bytes)
    config_yml = dsh_root / "config.yml"
    config_yml.write_text("sentinel: true\n", encoding="utf-8")
    project = tmp_path / "project"
    data_dir = tmp_path / "userdata" / "data"

    results = mcp_install.install_clients(
        ["dsh"],
        scope="user",
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )
    assert len(results) == 1
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["client"] == "dsh"
    assert result["scope"] == "user"
    assert result["status"] == "installed"
    assert result["changed"] is True

    patch_path = _dsh_patch_path(home)
    assert patch_path.is_file()
    assert result["config_path"] == str(patch_path)
    assert result["mcp"]["path"] == str(patch_path)
    assert result["mcp"]["action"] == "created"
    assert result["mcp"]["changed"] is True
    assert result["backup_path"] is None
    assert result["connector_id"] == "mcp-server-qualiquery"
    assert "bundle_dir" not in result and "bundle_files" not in result
    for key in ("next_step", "note"):
        assert result[key]
        assert "plugin_manager" not in result[key]
        assert "install_bundle" not in result[key]
        assert "bundle" not in result[key]
    assert "重启" in result["next_step"] and "连接器" in result["next_step"]
    assert str(patch_path) in result["next_step"]

    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert isinstance(rows, list) and len(rows) == 1
    assert rows[-1] == {"insert": [mcp_install.build_dsh_connector_item(data_dir)]}
    assert set(rows[0]) == {"insert"}, "新行必须包在顶层 insert: 项中，不能是 direct override"
    _assert_dsh_connector_row(rows[0]["insert"][0], data_dir=data_dir)

    canonical = mcp_install.canonical_skill_path().read_bytes()
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert result["skill_path"] == str(skill)
    assert skill.read_bytes() == canonical
    assert result["skill"]["action"] == "created"

    # 只改 patch 和 Skill：profile 的插件清单、config.yml 未被触碰
    assert profile_package.read_bytes() == profile_package_bytes
    assert config_yml.read_text(encoding="utf-8") == "sentinel: true\n"
    assert not (dsh_root / "package.json").exists()
    assert not (tmp_path / "userdata" / "dsh-bundle").exists()
    assert not (dsh_root / "dsh-bundle").exists()
    assert not data_dir.exists()

    report = mcp_install.format_report(
        results, scope="user", data_dir=data_dir, dry_run=False
    )
    assert "配置: " in report and str(patch_path) in report
    assert "下一步: " in report and "连接器" in report
    assert "bundle" not in report


def test_dsh_install_appends_row_preserving_other_rows_and_comments(
    tmp_path, monkeypatch, no_console_script
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_bytes(DSH_OTHER_ROWS.encode("utf-8"))
    original_rows = yaml.safe_load(DSH_OTHER_ROWS)
    original_bytes = patch_path.read_bytes()

    result = _install(["dsh"], tmp_path)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "installed"  # patch 更新 + Skill 新建
    assert result["mcp"]["action"] == "updated"
    assert result["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == original_bytes

    text = patch_path.read_text(encoding="utf-8")
    assert text.startswith("# 用户顶部注释：必须保留\n")
    for comment in ("# 注释 A：属于 mcp-server-other", "# 注释 C：属于 mcp-server-last"):
        assert comment in text
    for block in (
        "      other:\n        transport: stdio\n        command: other-mcp\n        args: []",
        "    args:\n      - serve",
        "    args: [mcp]",
    ):
        assert block in text
    rows = yaml.safe_load(text)
    assert rows[:3] == original_rows
    assert rows[-1] == {
        "insert": [mcp_install.build_dsh_connector_item(tmp_path / "data")]
    }
    _assert_dsh_connector_row(rows[3]["insert"][0], data_dir=tmp_path / "data")

    # 重复安装：语义相同 → unchanged，不重写也不产生新备份
    _backup(patch_path).unlink()
    first_bytes = patch_path.read_bytes()

    def _fail_write(*_args, **_kwargs):
        raise AssertionError("幂等 DSH 安装不应重写文件")

    monkeypatch.setattr(mcp_install, "_atomic_write_bytes", _fail_write)
    again = _install(["dsh"], tmp_path)[0]
    assert again["ok"] is True
    assert again["status"] == "unchanged"
    assert again["changed"] is False
    assert again["actions"] == []
    assert again["mcp"]["action"] == "unchanged"
    assert again["backup_path"] is None
    assert again["skill"]["action"] == "unchanged"
    assert patch_path.read_bytes() == first_bytes
    assert not _backup(patch_path).exists()


def test_dsh_install_migrates_legacy_direct_row_and_updates_on_change(
    tmp_path, monkeypatch, no_console_script
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_bytes(DSH_STALE_PATCH.encode("utf-8"))
    original_rows = yaml.safe_load(DSH_STALE_PATCH)
    assert original_rows[2]["id"] == "mcp-server-qualiquery"
    data_a = tmp_path / "data-a"
    data_b = tmp_path / "data-b"
    data_b.mkdir(parents=True)
    (data_b / "config.yml").write_text("mcp:\n  enable: true\n  port: 16200\n", encoding="utf-8")

    first = _install(["dsh"], tmp_path, data_dir=data_a)[0]
    assert first["ok"] is True, first.get("error")
    assert first["status"] == "installed"  # 连接器行更新 + Skill 新建
    assert first["mcp"]["action"] == "updated"
    assert first["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == DSH_STALE_PATCH.encode("utf-8")
    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert len(rows) == len(original_rows)
    for index in (0, 1, 3):
        assert rows[index] == original_rows[index]
    assert rows[2] == {"insert": [mcp_install.build_dsh_connector_item(data_a)]}
    _assert_dsh_connector_row(rows[2]["insert"][0], data_dir=data_a)
    text = patch_path.read_text(encoding="utf-8")
    assert text.startswith("# 用户顶部注释：必须保留\n")
    assert "# 注释 A：属于 mcp-server-other" in text
    assert "# 注释 B：在 qualiquery 行之前" in text
    assert "# 注释 C：属于 mcp-server-last" in text
    assert "stale-command" not in text

    # 同一 data_dir 再次安装 → unchanged，不重写、不备份
    first_bytes = patch_path.read_bytes()
    _backup(patch_path).unlink()
    again = _install(["dsh"], tmp_path, data_dir=data_a)[0]
    assert again["ok"] is True
    assert again["status"] == "unchanged"
    assert again["changed"] is False
    assert again["mcp"]["action"] == "unchanged"
    assert again["backup_path"] is None
    assert patch_path.read_bytes() == first_bytes
    assert not _backup(patch_path).exists()

    # data_dir 变化 → 原地替换连接器行并备份
    updated = _install(["dsh"], tmp_path, data_dir=data_b)[0]
    assert updated["ok"] is True, updated.get("error")
    assert updated["status"] == "updated"
    assert updated["changed"] is True
    assert updated["mcp"]["action"] == "updated"
    assert updated["skill"]["action"] == "unchanged"
    assert updated["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == first_bytes
    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert len(rows) == len(original_rows)
    for index in (0, 1, 3):
        assert rows[index] == original_rows[index]
    assert set(rows[2]) == {"insert"} and len(rows[2]["insert"]) == 1
    assert rows[2] == {"insert": [mcp_install.build_dsh_connector_item(data_b)]}
    _assert_dsh_connector_row(rows[2]["insert"][0], data_dir=data_b)
    text = patch_path.read_text(encoding="utf-8")
    assert text.startswith("# 用户顶部注释：必须保留\n")
    assert "# 注释 B：在 qualiquery 行之前" in text
    assert "# 注释 C：属于 mcp-server-last" in text

    # 数据目录 config.yml 的 mcp.port 变化 → URL 跟着更新，再次替换
    data_b.mkdir(parents=True, exist_ok=True)
    (data_b / "config.yml").write_text("mcp:\n  enable: true\n  port: 16199\n", encoding="utf-8")
    before_port_change = patch_path.read_bytes()
    replaced = _install(["dsh"], tmp_path, data_dir=data_b)[0]
    assert replaced["ok"] is True, replaced.get("error")
    assert replaced["status"] == "updated"
    assert replaced["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == before_port_change
    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert len(rows) == len(original_rows)
    for index in (0, 1, 3):
        assert rows[index] == original_rows[index]
    _assert_dsh_connector_row(rows[2]["insert"][0], data_dir=data_b)
    assert rows[2]["insert"][0]["config"]["url"] == "http://127.0.0.1:16199/mcp"

    _backup(patch_path).unlink()
    final_bytes = patch_path.read_bytes()
    final = _install(["dsh"], tmp_path, data_dir=data_b)[0]
    assert final["status"] == "unchanged"
    assert patch_path.read_bytes() == final_bytes
    assert not _backup(patch_path).exists()


@pytest.mark.parametrize(
    "bad_text",
    [
        "- id: [unterminated\n",
        "keep: true\n",
        "just-a-scalar\n",
        "[1, 2\n",
    ],
    ids=["broken-yaml", "top-level-mapping", "top-level-scalar", "unclosed-flow"],
)
def test_dsh_install_refuses_corrupt_or_non_list_yaml(tmp_path, no_console_script, bad_text):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_text(bad_text, encoding="utf-8")
    original = patch_path.read_bytes()

    result = _install(["dsh"], tmp_path)[0]
    assert result["ok"] is False
    assert result["status"] == "error"
    assert result["changed"] is False
    assert result["error"]
    assert ("YAML" in result["error"]) or ("顶层" in result["error"])
    assert result["config_path"] == str(patch_path)
    assert patch_path.read_bytes() == original
    assert not _backup(patch_path).exists()
    assert not (home / ".agents").exists(), "配置失败时不应安装 Skill"


def test_dsh_install_handles_empty_list_or_comment_only_patch(tmp_path, no_console_script):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_text("# 仅注释\n\n[]  # 结尾注释\n", encoding="utf-8")

    result = _install(["dsh"], tmp_path)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "installed"  # 空列表被替换 + Skill 新建
    assert result["mcp"]["action"] == "updated"
    assert result["backup_path"] == str(_backup(patch_path))
    text = patch_path.read_text(encoding="utf-8")
    assert "# 仅注释" in text
    assert "# 结尾注释" in text
    rows = yaml.safe_load(text)
    assert len(rows) == 1
    assert rows[-1] == {"insert": [mcp_install.build_dsh_connector_item(tmp_path / "data")]}
    _assert_dsh_connector_row(rows[0]["insert"][0], data_dir=tmp_path / "data")

    empty_home = tmp_path / "empty-home"
    empty_patch = _dsh_patch_path(empty_home)
    empty_patch.parent.mkdir(parents=True)
    empty_patch.write_text("", encoding="utf-8")
    result = _install(["dsh"], tmp_path, home=empty_home)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "installed"
    assert result["mcp"]["action"] == "updated"
    rows = yaml.safe_load(empty_patch.read_text(encoding="utf-8"))
    assert len(rows) == 1
    assert rows[-1] == {"insert": [mcp_install.build_dsh_connector_item(tmp_path / "data")]}
    _assert_dsh_connector_row(rows[0]["insert"][0], data_dir=tmp_path / "data")


def test_dsh_install_refuses_foreign_row_with_same_id(tmp_path, no_console_script):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    foreign = (
        "- id: mcp-server-qualiquery\n"
        "  name: '@deepseek-ai/dsh-someone-else/server'\n"
        "  config:\n"
        "    serverName: qualiquery\n"
    )
    patch_path.write_text(foreign, encoding="utf-8")
    original = patch_path.read_bytes()

    result = _install(["dsh"], tmp_path)[0]
    assert result["ok"] is False
    assert result["status"] == "error"
    assert result["changed"] is False
    assert "mcp-server-qualiquery" in result["error"]
    assert patch_path.read_bytes() == original
    assert not _backup(patch_path).exists()
    assert not (home / ".agents").exists()


def test_dsh_shared_insert_updates_only_inner_row_and_keeps_other_rows(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_bytes(DSH_SHARED_INSERT_PATCH.encode("utf-8"))
    original_rows = yaml.safe_load(DSH_SHARED_INSERT_PATCH)
    original_inner = original_rows[1]["insert"]
    assert [row["id"] for row in original_inner] == [
        "mcp-server-other",
        "mcp-server-qualiquery",
        "mcp-server-third",
    ]
    data_a = tmp_path / "data-a"
    data_b = tmp_path / "data-b"
    data_b.mkdir(parents=True)
    (data_b / "config.yml").write_text("mcp:\n  enable: true\n  port: 16200\n", encoding="utf-8")

    first = _install(["dsh"], tmp_path, data_dir=data_a)[0]
    assert first["ok"] is True, first.get("error")
    assert first["mcp"]["action"] == "updated"
    assert first["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == DSH_SHARED_INSERT_PATCH.encode("utf-8")
    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert len(rows) == 3, "共享 insert list 应原地更新，不得追加新的顶层 item"
    assert rows[0] == original_rows[0]
    assert rows[2] == original_rows[2]
    assert set(rows[1]) == {"insert"}
    inner = rows[1]["insert"]
    assert len(inner) == 3, "共享 insert 里的其它 rows 不得丢失"
    assert inner[0] == original_inner[0]
    assert inner[2] == original_inner[2]
    _assert_dsh_connector_row(inner[1], data_dir=data_a)
    assert inner[1] == mcp_install.build_dsh_connector_item(data_a)
    text = patch_path.read_text(encoding="utf-8")
    for comment in ("# 顶部注释", "# 共享 insert 之前", "# 尾部注释"):
        assert comment in text
    assert "stale-command" not in text
    assert "other-mcp" in text and "third-mcp" in text

    # 同内容重复安装 → unchanged，不重写、不备份
    first_bytes = patch_path.read_bytes()
    _backup(patch_path).unlink()
    again = _install(["dsh"], tmp_path, data_dir=data_a)[0]
    assert again["ok"] is True
    assert again["status"] == "unchanged"
    assert again["mcp"]["action"] == "unchanged"
    assert again["backup_path"] is None
    assert patch_path.read_bytes() == first_bytes
    assert not _backup(patch_path).exists()

    # data_dir 变化 → 仅替换共享列表里的 inner row，其它 rows 保持语义不变
    updated = _install(["dsh"], tmp_path, data_dir=data_b)[0]
    assert updated["ok"] is True, updated.get("error")
    assert updated["status"] == "updated"
    assert updated["mcp"]["action"] == "updated"
    assert updated["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == first_bytes
    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert len(rows) == 3
    assert rows[0] == original_rows[0]
    assert rows[2] == original_rows[2]
    inner = rows[1]["insert"]
    assert len(inner) == 3
    assert inner[0] == original_inner[0]
    assert inner[2] == original_inner[2]
    assert inner[1] == mcp_install.build_dsh_connector_item(data_b)
    text = patch_path.read_text(encoding="utf-8")
    for comment in ("# 顶部注释", "# 共享 insert 之前", "# 尾部注释"):
        assert comment in text


def test_dsh_uninstall_shared_insert_keeps_other_rows_and_wrapper(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_bytes(DSH_SHARED_INSERT_PATCH.encode("utf-8"))
    original_rows = yaml.safe_load(DSH_SHARED_INSERT_PATCH)
    original_inner = original_rows[1]["insert"]
    data_dir = tmp_path / "data"

    installed = _install(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert installed["ok"] is True, installed.get("error")
    assert installed["mcp"]["action"] == "updated"
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert skill.is_file()
    pre_uninstall = patch_path.read_bytes()

    result = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["mcp"]["action"] == "updated"
    assert result["skill"]["action"] == "removed"
    assert _backup(patch_path).read_bytes() == pre_uninstall
    text = patch_path.read_text(encoding="utf-8")
    rows = yaml.safe_load(text)
    assert rows == [
        original_rows[0],
        {"insert": [original_inner[0], original_inner[2]]},
        original_rows[2],
    ]
    assert [row["id"] for row in rows[1]["insert"]] == [
        "mcp-server-other",
        "mcp-server-third",
    ]
    assert "mcp-server-qualiquery" not in text
    for comment in ("# 顶部注释", "# 共享 insert 之前", "# 尾部注释"):
        assert comment in text
    for needle in ("serverName: other", "command: other-mcp", "serverName: third", "command: third-mcp"):
        assert needle in text
    assert not skill.exists()

    _backup(patch_path).unlink()
    patch_bytes = patch_path.read_bytes()
    again = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert again["ok"] is True
    assert again["status"] == "not-installed"
    assert again["mcp"]["action"] == "not-present"
    assert patch_path.read_bytes() == patch_bytes
    assert not _backup(patch_path).exists()


def test_dsh_uninstall_removes_legacy_direct_row_and_preserves_other_rows(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    legacy_text = (
        "# 顶部注释\n"
        "- id: mcp\n"
        "  name: '@deepseek-ai/dsh-mcp-manager'\n"
        "  config:\n"
        "    servers: {}\n"
        "# legacy 行之前\n"
        "- id: mcp-server-qualiquery\n"
        "  name: '@deepseek-ai/dsh-mcp-manager/server'\n"
        "  config:\n"
        "    serverName: qualiquery\n"
        "    transport: stdio\n"
        "    command: old-command\n"
        "    args: []\n"
        "# 尾部注释\n"
        "- id: mcp-server-last\n"
        "  name: '@deepseek-ai/dsh-mcp-manager/server'\n"
        "  config:\n"
        "    serverName: last\n"
    )
    patch_path.write_bytes(legacy_text.encode("utf-8"))
    result = _uninstall(["dsh"], tmp_path, home=home)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["mcp"]["action"] == "updated"
    assert _backup(patch_path).read_bytes() == legacy_text.encode("utf-8")
    text = patch_path.read_text(encoding="utf-8")
    rows = yaml.safe_load(text)
    assert rows == [
        {"id": "mcp", "name": "@deepseek-ai/dsh-mcp-manager", "config": {"servers": {}}},
        {
            "id": "mcp-server-last",
            "name": "@deepseek-ai/dsh-mcp-manager/server",
            "config": {"serverName": "last"},
        },
    ]
    assert "mcp-server-qualiquery" not in text
    assert "old-command" not in text
    for comment in ("# 顶部注释", "# legacy 行之前", "# 尾部注释"):
        assert comment in text

    # 仅剩 legacy direct 行的文件：移除后写空列表
    only_home = tmp_path / "only-home"
    only_patch = _dsh_patch_path(only_home)
    only_patch.parent.mkdir(parents=True)
    only_legacy = (
        "# 仅剩注释\n"
        "- id: mcp-server-qualiquery\n"
        "  name: '@deepseek-ai/dsh-mcp-manager/server'\n"
        "  config:\n"
        "    serverName: qualiquery\n"
        "    transport: stdio\n"
        "    command: old-command\n"
        "    args: []\n"
    )
    only_patch.write_bytes(only_legacy.encode("utf-8"))
    removed = _uninstall(["dsh"], tmp_path, home=only_home)[0]
    assert removed["ok"] is True, removed.get("error")
    assert removed["status"] == "uninstalled"
    text = only_patch.read_text(encoding="utf-8")
    assert "# 仅剩注释" in text
    assert yaml.safe_load(text) == []


@pytest.mark.parametrize(
    "layout",
    ["two-direct", "direct-and-insert", "two-in-one-insert", "two-insert-items"],
)
def test_dsh_rejects_multiple_connector_rows(tmp_path, no_console_script, layout):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    data_dir = tmp_path / "data"
    item = mcp_install.build_dsh_connector_item(data_dir)
    direct = {
        "id": "mcp-server-qualiquery",
        "name": "@deepseek-ai/dsh-mcp-manager/server",
        "config": {"serverName": "qualiquery", "transport": "stdio"},
    }
    rows_by_layout = {
        "two-direct": [direct, direct],
        "direct-and-insert": [direct, {"insert": [item]}],
        "two-in-one-insert": [{"insert": [item, item]}],
        "two-insert-items": [{"insert": [item]}, {"insert": [item]}],
    }
    text = yaml.safe_dump(rows_by_layout[layout], sort_keys=False)
    patch_path.write_bytes(text.encode("utf-8"))
    original = patch_path.read_bytes()

    installed = _install(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert installed["ok"] is False
    assert installed["status"] == "error"
    assert "多个" in installed["error"]
    assert patch_path.read_bytes() == original
    assert not _backup(patch_path).exists()
    assert not (home / ".agents").exists()

    removed = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert removed["ok"] is False
    assert removed["status"] == "error"
    assert "多个" in removed["error"]
    assert patch_path.read_bytes() == original
    assert not _backup(patch_path).exists()


def test_dsh_scope_user_and_project_skill_paths_and_no_skill(tmp_path, no_console_script):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"

    project_result = mcp_install.install_clients(
        ["dsh"],
        scope="project",
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )[0]
    assert project_result["ok"] is True, project_result.get("error")
    assert project_result["client"] == "dsh"
    assert project_result["scope"] == "project"
    assert project_result["status"] == "installed"
    patch_path = _dsh_patch_path(home)
    assert project_result["config_path"] == str(patch_path), "project scope 也写 profile patch"
    assert patch_path.is_file()
    _assert_dsh_connector_row(
        yaml.safe_load(patch_path.read_text(encoding="utf-8"))[0]["insert"][0],
        data_dir=data_dir,
    )
    canonical = mcp_install.canonical_skill_path().read_bytes()
    project_skill = project / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert project_result["skill_path"] == str(project_skill)
    assert project_skill.read_bytes() == canonical
    assert not (home / ".agents" / "skills" / "qualiquery" / "SKILL.md").exists()
    assert (
        mcp_install.client_config_path(
            "dsh",
            "project",
            home=home,
            project_root=project,
            env={},
            platform=PLATFORM,
        )
        == patch_path
    )

    # 连接器行是 profile 级、与 scope 无关；换 scope 仅影响 Skill 位置
    user_result = mcp_install.install_clients(
        ["dsh"],
        scope="user",
        home=home,
        project_root=project,
        data_dir=data_dir,
        env={},
        platform=PLATFORM,
    )[0]
    assert user_result["ok"] is True, user_result.get("error")
    assert user_result["config_path"] == str(patch_path)
    assert user_result["mcp"]["action"] == "unchanged"
    user_skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert user_result["skill_path"] == str(user_skill)
    assert user_result["skill"]["action"] == "created"
    assert user_skill.read_bytes() == canonical

    # --no-skill：只写/更新连接器行，不安装 Skill
    no_skill_home = tmp_path / "home-no-skill"
    no_skill = mcp_install.install_clients(
        ["dsh"],
        scope="user",
        home=no_skill_home,
        project_root=project,
        data_dir=data_dir,
        install_skill=False,
        env={},
        platform=PLATFORM,
    )[0]
    assert no_skill["ok"] is True, no_skill.get("error")
    assert no_skill["status"] == "installed"
    assert no_skill["skill_path"] is None
    assert no_skill["skill"] is None
    assert _dsh_patch_path(no_skill_home).is_file()
    assert not (no_skill_home / ".agents").exists()


def test_dsh_patch_path_env_precedence_and_install_uses_env(tmp_path, no_console_script):
    home = tmp_path / "home"
    project = tmp_path / "project"
    dsh_home = tmp_path / "custom-dsh"
    profile_dir = tmp_path / "custom-profile"

    assert mcp_install.dsh_profile_patch_path(home, {}) == _dsh_patch_path(home)
    assert mcp_install.dsh_profile_patch_path(home, {"DSH_HOME": str(dsh_home)}) == (
        dsh_home / "profiles" / "desktop" / "cordis.patch.yml"
    )
    assert mcp_install.dsh_profile_patch_path(
        home, {"DSH_HOME": str(dsh_home), "DSH_PROFILE": "work"}
    ) == (dsh_home / "profiles" / "work" / "cordis.patch.yml")
    assert mcp_install.dsh_profile_patch_path(
        home,
        {
            "DSH_HOME": str(dsh_home),
            "DSH_PROFILE": "work",
            "DSH_PROFILE_DIR": str(profile_dir),
        },
    ) == (profile_dir / "cordis.patch.yml")
    # 相对路径环境变量不参与定位，回退到默认 home/.dsh/profiles/desktop
    assert mcp_install.dsh_profile_patch_path(
        home, {"DSH_HOME": "relative-dsh", "DSH_PROFILE_DIR": "relative-profile"}
    ) == _dsh_patch_path(home)
    assert mcp_install.client_config_path(
        "dsh",
        "user",
        home=home,
        project_root=project,
        env={"DSH_PROFILE_DIR": str(profile_dir)},
        platform=PLATFORM,
    ) == (profile_dir / "cordis.patch.yml")

    # install 优先用 DSH_PROFILE_DIR，不碰 DSH_HOME 或 home/.dsh
    data_dir = tmp_path / "data"
    result = _install(
        ["dsh"],
        tmp_path,
        env={"DSH_PROFILE_DIR": str(profile_dir), "DSH_HOME": str(dsh_home)},
    )[0]
    assert result["ok"] is True, result.get("error")
    patch_path = profile_dir / "cordis.patch.yml"
    assert result["config_path"] == str(patch_path)
    assert patch_path.is_file()
    assert not (dsh_home / "profiles").exists()
    assert not _dsh_patch_path(home).exists()
    _assert_dsh_connector_row(
        yaml.safe_load(patch_path.read_text(encoding="utf-8"))[0]["insert"][0],
        data_dir=data_dir,
    )

    # install 用 DSH_HOME + DSH_PROFILE；Skill 仍按 scope 放 home
    home2 = tmp_path / "home2"
    result = _install(
        ["dsh"], tmp_path, home=home2, env={"DSH_HOME": str(dsh_home), "DSH_PROFILE": "work"}
    )[0]
    assert result["ok"] is True, result.get("error")
    work_patch = dsh_home / "profiles" / "work" / "cordis.patch.yml"
    assert result["config_path"] == str(work_patch)
    assert work_patch.is_file()
    assert result["skill_path"] == str(home2 / ".agents" / "skills" / "qualiquery" / "SKILL.md")
    assert result["skill_path"] and Path(result["skill_path"]).is_file()

    # uninstall 也从同一 env 定位
    removed = _uninstall(
        ["dsh"],
        tmp_path,
        home=home2,
        env={"DSH_HOME": str(dsh_home), "DSH_PROFILE": "work"},
    )[0]
    assert removed["ok"] is True, removed.get("error")
    assert removed["status"] == "uninstalled"
    assert yaml.safe_load(work_patch.read_text(encoding="utf-8")) == []
    assert not (home2 / ".agents" / "skills" / "qualiquery" / "SKILL.md").exists()


# ---------------------------------------------------------------------------
# dry-run 与卸载
# ---------------------------------------------------------------------------


def test_dry_run_plans_every_client_and_creates_nothing(tmp_path, no_console_script):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    results = mcp_install.install_clients(
        ALL_CLIENTS,
        scope="user",
        home=home,
        project_root=project,
        data_dir=data_dir,
        dry_run=True,
        env={},
        platform=PLATFORM,
    )
    assert len(results) == len(ALL_CLIENTS)
    for result in results:
        assert result["ok"] is True, (result["client"], result.get("error"))
        assert result["status"] == "planned", result["client"]
        assert result["changed"] is True
        assert result["actions"], result["client"]
        assert all(action.startswith("would create: ") for action in result["actions"]), (
            result["client"],
            result["actions"],
        )
    assert not home.exists()
    assert not project.exists()
    assert not data_dir.exists()
    assert not (tmp_path / "dsh-bundle").exists()
    assert not (home / ".dsh").exists()


def test_dry_run_with_existing_config_plans_update_without_writing(tmp_path, no_console_script):
    home = tmp_path / "home"
    home.mkdir()
    config = home / ".claude.json"
    original = b'{"other": 1}\n'
    config.write_bytes(original)
    skill = home / ".claude" / "skills" / "qualiquery" / "SKILL.md"

    results = mcp_install.install_clients(
        ["claude-code"],
        scope="user",
        home=home,
        project_root=tmp_path / "project",
        data_dir=tmp_path / "data",
        dry_run=True,
        env={},
        platform=PLATFORM,
    )
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "planned"
    assert result["changed"] is True
    assert result["mcp"]["action"] == "would-update"
    assert result["skill"]["action"] == "would-create"
    assert result["mcp"]["backup_path"] == str(_backup(config))
    assert result["actions"] == [
        f"would update: {config}",
        f"would create: {skill}",
    ]
    assert config.read_bytes() == original
    assert not _backup(config).exists()
    assert not skill.exists()


def test_dry_run_uninstall_plans_removal_without_changes(tmp_path, no_console_script):
    _install(["claude-code"], tmp_path)
    home = tmp_path / "home"
    config = home / ".claude.json"
    skill = home / ".claude" / "skills" / "qualiquery" / "SKILL.md"
    config_before = config.read_bytes()
    skill_before = skill.read_bytes()

    results = _uninstall(["claude-code"], tmp_path, dry_run=True)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "would-uninstall"
    assert result["changed"] is True
    assert result["actions"] == [
        f"would update: {config}",
        f"would remove: {skill}",
    ]
    assert config.read_bytes() == config_before
    assert skill.read_bytes() == skill_before
    assert not _backup(config).exists()


def test_uninstall_claude_code_removes_entry_and_skill_but_keeps_others(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    home.mkdir()
    config = home / ".claude.json"
    config.write_text(
        json.dumps({"keep": True, "mcpServers": {"other": {"command": "other-mcp"}}}),
        encoding="utf-8",
    )
    _install(["claude-code"], tmp_path)
    skill = home / ".claude" / "skills" / "qualiquery" / "SKILL.md"
    assert skill.is_file()
    pre_uninstall = config.read_bytes()

    results = _uninstall(["claude-code"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["changed"] is True
    assert result["mcp"]["action"] == "updated"
    assert result["mcp"]["changed"] is True
    assert result["skill"]["action"] == "removed"
    assert result["backup_path"] == str(_backup(config))
    assert _backup(config).read_bytes() == pre_uninstall

    doc = json.loads(config.read_text(encoding="utf-8"))
    assert doc["keep"] is True
    assert doc["mcpServers"]["other"] == {"command": "other-mcp"}
    assert "qualiquery" not in doc["mcpServers"]
    assert not skill.exists()
    assert not skill.parent.exists()

    again = _uninstall(["claude-code"], tmp_path)
    assert again[0]["ok"] is True
    assert again[0]["status"] == "not-installed"
    assert again[0]["changed"] is False
    assert again[0]["actions"] == []


def test_uninstall_preserves_modified_skill(tmp_path, no_console_script):
    _install(["claude-code"], tmp_path)
    home = tmp_path / "home"
    config = home / ".claude.json"
    skill = home / ".claude" / "skills" / "qualiquery" / "SKILL.md"
    custom_bytes = b"user customized skill, do not delete\n"
    skill.write_bytes(custom_bytes)

    results = _uninstall(["claude-code"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["changed"] is True
    assert result["skill"]["action"] == "kept-modified"
    assert result["skill"]["changed"] is False
    assert skill.read_bytes() == custom_bytes
    doc = json.loads(config.read_text(encoding="utf-8"))
    assert "qualiquery" not in doc["mcpServers"]


CODEX_ORIGINAL = (
    "# 顶部注释\n"
    'model = "gpt-5"\n'
    "\n"
    "[mcp_servers.other]\n"
    'command = "other-mcp"\n'
    'args = ["serve"]\n'
    "\n"
    "[profiles.fast]\n"
    'model = "o4-mini"\n'
)


def test_uninstall_codex_toml_preserves_other_content(tmp_path, no_console_script):
    home = tmp_path / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(CODEX_ORIGINAL, encoding="utf-8")
    _install(["codex"], tmp_path)
    assert (home / ".agents" / "skills" / "qualiquery" / "SKILL.md").is_file()
    pre_uninstall = config.read_bytes()

    results = _uninstall(["codex"], tmp_path)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["changed"] is True
    assert result["mcp"]["action"] == "updated"
    assert result["mcp"]["changed"] is True
    assert result["skill"]["action"] == "removed"
    assert _backup(config).read_bytes() == pre_uninstall

    text = config.read_text(encoding="utf-8")
    assert "# 顶部注释" in text
    assert tomllib.loads(text) == tomllib.loads(CODEX_ORIGINAL)
    assert "[mcp_servers.qualiquery]" not in text
    assert not (home / ".agents" / "skills" / "qualiquery" / "SKILL.md").exists()

    again = _uninstall(["codex"], tmp_path)
    assert again[0]["ok"] is True
    assert again[0]["status"] == "not-installed"
    assert again[0]["changed"] is False


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("corrupt-yaml", "- id: [unterminated\n"),
        ("top-level-mapping", "keep: true\n"),
        (
            "foreign-module",
            "- id: mcp-server-qualiquery\n"
            "  name: '@deepseek-ai/dsh-someone-else/server'\n"
            "  config: {}\n",
        ),
        (
            "missing-name",
            "- id: mcp-server-qualiquery\n"
            "  config:\n"
            "    serverName: qualiquery\n",
        ),
        (
            "unexpected-config-structure",
            "- id: mcp-server-qualiquery\n"
            "  name: '@deepseek-ai/dsh-mcp-manager/server'\n"
            "  config: not-a-mapping\n",
        ),
        (
            "insert-foreign-module",
            "- insert:\n"
            "    - id: mcp-server-other\n"
            "      name: '@deepseek-ai/dsh-mcp-manager/server'\n"
            "      config: {serverName: other}\n"
            "    - id: mcp-server-qualiquery\n"
            "      name: '@deepseek-ai/dsh-someone-else/server'\n"
            "      config: {}\n",
        ),
        (
            "insert-unexpected-config-structure",
            "- insert:\n"
            "    - id: mcp-server-qualiquery\n"
            "      name: '@deepseek-ai/dsh-mcp-manager/server'\n"
            "      config: not-a-mapping\n",
        ),
    ],
)
def test_dsh_uninstall_refuses_broken_or_foreign_patch(
    tmp_path, no_console_script, label, text
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_text(text, encoding="utf-8")
    original = patch_path.read_bytes()
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    canonical = mcp_install.canonical_skill_path().read_bytes()
    skill.write_bytes(canonical)

    result = _uninstall(["dsh"], tmp_path, home=home)[0]
    assert result["ok"] is False, label
    assert result["status"] == "error"
    assert result["changed"] is False
    assert result["error"]
    assert result["config_path"] == str(patch_path)
    assert patch_path.read_bytes() == original
    assert not _backup(patch_path).exists()
    assert skill.read_bytes() == canonical, "配置报错时不应删除 Skill"


def test_dsh_uninstall_not_installed_when_patch_or_row_absent(tmp_path, no_console_script):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    result = _uninstall(["dsh"], tmp_path, home=home)[0]
    assert result["ok"] is True
    assert result["status"] == "not-installed"
    assert result["changed"] is False
    assert result["actions"] == []
    assert result["mcp"]["action"] == "not-present"
    assert not patch_path.exists()
    assert not patch_path.parent.exists()
    assert not _backup(patch_path).exists()

    patch_path.parent.mkdir(parents=True)
    patch_path.write_bytes(DSH_OTHER_ROWS.encode("utf-8"))
    original = patch_path.read_bytes()
    result = _uninstall(["dsh"], tmp_path, home=home)[0]
    assert result["ok"] is True
    assert result["status"] == "not-installed"
    assert result["changed"] is False
    assert result["mcp"]["action"] == "not-present"
    assert patch_path.read_bytes() == original
    assert not _backup(patch_path).exists()


def test_dsh_uninstall_removes_connector_row_and_skill_keeps_other_rows_and_comments(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_bytes(DSH_STALE_PATCH.encode("utf-8"))
    data_dir = tmp_path / "userdata" / "data"
    original_rows = yaml.safe_load(DSH_STALE_PATCH)

    installed = _install(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert installed["ok"] is True, installed.get("error")
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert skill.is_file()
    pre_uninstall = patch_path.read_bytes()
    # 旧版本留下的插件 bundle 目录不由本命令管理，卸载不应删除或改动
    legacy_bundle = tmp_path / "userdata" / "dsh-bundle" / "qualiquery-dsh"
    legacy_bundle.mkdir(parents=True)
    legacy_marker = legacy_bundle / "package.json"
    legacy_marker.write_text('{"name": "qualiquery-dsh-bundle"}', encoding="utf-8")

    result = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["changed"] is True
    assert result["config_path"] == str(patch_path)
    assert result["connector_id"] == "mcp-server-qualiquery"
    assert result["mcp"] == {
        "path": str(patch_path),
        "action": "updated",
        "changed": True,
        "backup_path": str(_backup(patch_path)),
    }
    assert result["backup_path"] == str(_backup(patch_path))
    assert _backup(patch_path).read_bytes() == pre_uninstall
    assert result["skill"]["action"] == "removed"
    assert not skill.exists()
    assert not skill.parent.exists()

    text = patch_path.read_text(encoding="utf-8")
    rows = yaml.safe_load(text)
    expected_rows = [row for row in original_rows if row["id"] != "mcp-server-qualiquery"]
    assert rows == expected_rows
    assert [row["id"] for row in rows] == ["mcp", "mcp-server-other", "mcp-server-last"]
    assert "mcp-server-qualiquery" not in text
    assert "stale-command" not in text
    assert text.startswith("# 用户顶部注释：必须保留\n")
    for needle in (
        "# 注释 A：属于 mcp-server-other",
        "# 注释 B：在 qualiquery 行之前",
        "# 注释 C：属于 mcp-server-last",
        "    serverName: other\n",
        "      other:\n        transport: stdio\n        command: other-mcp\n        args: []",
        "    args:\n      - serve",
        "    serverName: last\n",
        "    command: last-mcp\n",
        "    args: [mcp]",
    ):
        assert needle in text
    assert legacy_marker.read_text(encoding="utf-8") == '{"name": "qualiquery-dsh-bundle"}'
    assert legacy_bundle.is_dir()

    # 再次卸载：配置 not-present、Skill 不存在 → not-installed，patch 不变、不再备份
    patch_bytes = patch_path.read_bytes()
    _backup(patch_path).unlink()
    again = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert again["ok"] is True
    assert again["status"] == "not-installed"
    assert again["changed"] is False
    assert again["actions"] == []
    assert again["mcp"]["action"] == "not-present"
    assert again["skill"]["action"] == "not-present"
    assert patch_path.read_bytes() == patch_bytes
    assert not _backup(patch_path).exists()


def test_dsh_uninstall_on_fresh_install_writes_empty_list_and_is_idempotent(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    data_dir = tmp_path / "data"
    installed = _install(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert installed["ok"] is True, installed.get("error")
    patch_path = _dsh_patch_path(home)
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert skill.is_file()

    result = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["skill"]["action"] == "removed"
    assert not skill.exists()
    text = patch_path.read_text(encoding="utf-8")
    assert yaml.safe_load(text) == []
    assert text.strip() == "[]"
    backup_text = _backup(patch_path).read_text(encoding="utf-8")
    assert backup_text.startswith("- insert:\n")
    assert "- id: mcp-server-qualiquery" in backup_text

    again = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert again["ok"] is True
    assert again["status"] == "not-installed"
    assert again["changed"] is False
    assert again["mcp"]["action"] == "not-present"
    assert again["skill"]["action"] == "not-present"
    assert patch_path.read_text(encoding="utf-8") == text


def test_dsh_uninstall_keeps_comments_when_no_rows_remain(tmp_path, no_console_script):
    home = tmp_path / "home"
    patch_path = _dsh_patch_path(home)
    patch_path.parent.mkdir(parents=True)
    patch_path.write_text("# 仅保留的注释\n", encoding="utf-8")
    installed = _install(["dsh"], tmp_path, home=home)[0]
    assert installed["ok"] is True, installed.get("error")
    assert "# 仅保留的注释" in patch_path.read_text(encoding="utf-8")

    result = _uninstall(["dsh"], tmp_path, home=home)[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    text = patch_path.read_text(encoding="utf-8")
    assert "# 仅保留的注释" in text
    assert yaml.safe_load(text) == []


def test_dsh_dry_run_install_and_uninstall_do_not_write(tmp_path, no_console_script):
    home = tmp_path / "home"
    data_dir = tmp_path / "data"
    skill_path = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    patch_path = _dsh_patch_path(home)

    planned = _install(["dsh"], tmp_path, home=home, data_dir=data_dir, dry_run=True)[0]
    assert planned["ok"] is True, planned.get("error")
    assert planned["status"] == "planned"
    assert planned["changed"] is True
    assert planned["config_path"] == str(patch_path)
    assert planned["mcp"]["action"] == "would-create"
    assert planned["mcp"]["backup_path"] is None
    assert planned["skill"]["action"] == "would-create"
    assert planned["actions"] == [
        f"would create: {patch_path}",
        f"would create: {skill_path}",
    ]
    assert not home.exists()
    assert not data_dir.exists()

    installed = _install(["dsh"], tmp_path, home=home, data_dir=data_dir)[0]
    assert installed["ok"] is True, installed.get("error")
    patch_before = patch_path.read_bytes()
    skill_before = skill_path.read_bytes()

    planned_u = _uninstall(["dsh"], tmp_path, home=home, data_dir=data_dir, dry_run=True)[0]
    assert planned_u["ok"] is True, planned_u.get("error")
    assert planned_u["status"] == "would-uninstall"
    assert planned_u["mcp"]["action"] == "would-update"
    assert planned_u["mcp"]["backup_path"] == str(_backup(patch_path))
    assert planned_u["skill"]["action"] == "would-remove"
    assert patch_path.read_bytes() == patch_before
    assert skill_path.read_bytes() == skill_before
    assert not _backup(patch_path).exists()


# ---------------------------------------------------------------------------
# 客户端探测
# ---------------------------------------------------------------------------


def test_detect_clients_by_home_layout(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert mcp_install.detect_clients(home, env={}, platform=PLATFORM) == []
    assert mcp_install.detect_clients(home, platform=PLATFORM) == [], "不应受本机环境变量污染"

    (home / ".claude.json").write_text("{}", encoding="utf-8")
    (home / ".codex").mkdir()
    (home / ".cursor").mkdir()
    (home / ".copilot").mkdir()
    (home / ".cline").mkdir()
    (home / ".codeium").mkdir()
    (home / ".gemini").mkdir()
    (home / ".dsh").mkdir()
    (home / "AppData" / "Roaming" / "Claude").mkdir(parents=True)

    detected = mcp_install.detect_clients(home, env={}, platform=PLATFORM)
    assert detected == [
        "claude-code",
        "codex",
        "cursor",
        "vscode",
        "cline",
        "claude-desktop",
        "windsurf",
        "gemini",
        "dsh",
    ]


def test_detect_clients_honors_appdata_and_dsh_home_env(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    appdata = tmp_path / "appdata"
    (appdata / "Claude").mkdir(parents=True)
    (appdata / "Code").mkdir(parents=True)

    detected = mcp_install.detect_clients(
        home, env={"APPDATA": str(appdata)}, platform=PLATFORM
    )
    assert detected == ["vscode", "claude-desktop"]
    assert mcp_install.detect_clients(home, env={}, platform=PLATFORM) == []

    dsh_home = tmp_path / "custom-dsh"
    assert "dsh" not in mcp_install.detect_clients(
        home, env={"DSH_HOME": str(dsh_home)}, platform=PLATFORM
    )
    dsh_home.mkdir()
    assert "dsh" in mcp_install.detect_clients(
        home, env={"DSH_HOME": str(dsh_home)}, platform=PLATFORM
    )
    dsh_profile_dir = tmp_path / "custom-profile"
    assert "dsh" not in mcp_install.detect_clients(
        home, env={"DSH_PROFILE_DIR": str(dsh_profile_dir)}, platform=PLATFORM
    )
    dsh_profile_dir.mkdir()
    assert "dsh" in mcp_install.detect_clients(
        home, env={"DSH_PROFILE_DIR": str(dsh_profile_dir)}, platform=PLATFORM
    )
    assert "dsh" not in mcp_install.detect_clients(
        home, env={"DSH_PROFILE_DIR": "relative-profile", "DSH_HOME": "relative-dsh"},
        platform=PLATFORM,
    )


# ---------------------------------------------------------------------------
# CLI：parser 与 main_from_args
# ---------------------------------------------------------------------------


def test_parse_args_accepts_mcp_install_flags_and_keeps_existing_flags():
    args = _main_parse(["mcp-install", "--client", "cursor", "--dry-run"])
    assert args.command == "mcp-install"
    assert args.client == ["cursor"]
    assert args.dry_run is True
    assert args.install_all is False
    assert args.scope == "user"
    assert args.list_clients is False
    assert args.uninstall is False

    args = _main_parse(
        [
            "mcp-install",
            "--client",
            "claude-code",
            "--client",
            "dsh",
            "--all",
            "--scope",
            "project",
            "--json",
            "--no-skill",
            "--project-dir",
            "some-project",
            "--data-dir",
            "some-data",
            "--uninstall",
            "--yes",
            "--force",
            "--list-clients",
        ]
    )
    assert args.command == "mcp-install"
    assert args.client == ["claude-code", "dsh"]
    assert args.install_all is True
    assert args.scope == "project"
    assert args.json_output is True
    assert args.no_skill is True
    assert args.project_dir == "some-project"
    assert args.data_dir == "some-data"
    assert args.uninstall is True
    assert args.assume_yes is True
    assert args.force is True
    assert args.list_clients is True

    existing = _main_parse(["mcp", "--host", "127.0.0.1", "--port", "9000"])
    assert existing.command == "mcp"
    assert existing.host == "127.0.0.1"
    assert existing.port == 9000
    assert _main_parse([]).command == "serve"


def test_main_from_args_installs_with_json_payload(tmp_path, capsys, no_console_script):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    args = _main_parse(
        [
            "mcp-install",
            "--client",
            "cursor",
            "--json",
            "--data-dir",
            str(data_dir),
            "--project-dir",
            str(project),
        ]
    )
    code = mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM)
    out = capsys.readouterr().out
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["command"] == "install"
    assert payload["scope"] == "user"
    assert payload["dry_run"] is False
    assert payload["data_dir"] == str(data_dir)
    assert len(payload["clients"]) == 1
    result = payload["clients"][0]
    assert result["client"] == "cursor"
    assert result["ok"] is True
    config = home / ".cursor" / "mcp.json"
    assert result["config_path"] == str(config)
    assert config.is_file()
    assert result["skill_path"] == str(home / ".agents" / "skills" / "qualiquery" / "SKILL.md")


def test_main_from_args_returns_one_for_explicit_unsupported_project_scope(
    tmp_path, capsys, no_console_script
):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    args = _main_parse(
        [
            "mcp-install",
            "--client",
            "cline",
            "--scope",
            "project",
            "--json",
            "--data-dir",
            str(data_dir),
            "--project-dir",
            str(project),
        ]
    )
    code = mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["ok"] is False
    assert len(payload["clients"]) == 1
    result = payload["clients"][0]
    assert result["client"] == "cline"
    assert result["ok"] is False
    assert result["status"] == "unsupported"
    assert "project" in result["error"]
    assert not home.exists()
    assert not project.exists()
    assert not data_dir.exists()


def test_main_from_args_unknown_client_returns_one(tmp_path, capsys):
    args = _main_parse(["mcp-install", "--client", "nope", "--json"])
    code = mcp_install.main_from_args(
        args, home=tmp_path / "home", env={}, platform=PLATFORM
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["ok"] is False
    assert "未知客户端" in payload["error"]


def test_main_from_args_list_clients_json_and_human(tmp_path, capsys):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".codex").mkdir()
    (home / ".gemini").mkdir()

    args = _main_parse(["mcp-install", "--list-clients", "--json"])
    code = mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [item["name"] for item in payload["supported"]] == list(mcp_install.CLIENT_NAMES)
    assert payload["detected"] == ["codex", "gemini"]
    for item in payload["supported"]:
        assert {"name", "label", "scopes", "skill", "detected"} <= set(item)
        assert isinstance(item["scopes"], list)
        assert isinstance(item["skill"], bool)
        assert isinstance(item["detected"], bool)
    assert not payload["supported"][0]["detected"]
    assert payload["data_dir"]
    assert payload["dsh_patch_path"] == str(_dsh_patch_path(home))
    assert "dsh_bundle_dir" not in payload

    args_human = _main_parse(["mcp-install", "--list-clients"])
    code = mcp_install.main_from_args(args_human, home=home, env={}, platform=PLATFORM)
    out = capsys.readouterr().out
    assert code == 0
    assert "支持的 MCP 客户端" in out
    for name in mcp_install.CLIENT_NAMES:
        assert name in out
    assert "已检测到: codex, gemini" in out
    assert "DSH connector 将写入" in out and str(_dsh_patch_path(home)) in out
    assert "bundle" not in out
    assert not (home / ".agents").exists()


def test_main_from_args_auto_detects_and_filters_by_scope(tmp_path, capsys, no_console_script):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".cursor").mkdir()
    (home / ".gemini").mkdir()
    (home / ".cline").mkdir()

    args_project = _main_parse(
        [
            "mcp-install",
            "--json",
            "--scope",
            "project",
            "--data-dir",
            str(tmp_path / "data-project"),
            "--project-dir",
            str(tmp_path / "project"),
        ]
    )
    code = mcp_install.main_from_args(args_project, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert [result["client"] for result in payload["clients"]] == ["cursor", "gemini"]
    assert all(result["ok"] for result in payload["clients"])

    args_user = _main_parse(["mcp-install", "--json", "--data-dir", str(tmp_path / "data-user")])
    code = mcp_install.main_from_args(args_user, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    names = [result["client"] for result in payload["clients"]]
    assert names == ["cursor", "cline", "gemini"]
    assert all(result["ok"] for result in payload["clients"])
    assert (home / ".cline" / "data" / "settings" / "cline_mcp_settings.json").is_file()


def test_main_from_args_auto_without_detected_clients_is_noop(tmp_path, capsys, no_console_script, monkeypatch):
    monkeypatch.setattr(mcp_install.importlib.util, "find_spec", lambda name: None)
    home = tmp_path / "home"
    home.mkdir()
    data_dir = tmp_path / "data"
    args = _main_parse(["mcp-install", "--json", "--data-dir", str(data_dir)])
    code = mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["clients"] == []
    assert "未检测到" in payload["message"]
    assert not data_dir.exists()
    assert not (home / ".agents").exists()
    assert not (home / ".claude").exists()


def test_explicit_empty_client_does_not_trigger_auto_install(tmp_path, capsys):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    args = _main_parse(["mcp-install", "--client", " , ", "--json"])
    assert mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM) == 1
    assert "--client" in json.loads(capsys.readouterr().out)["error"]
    assert not (home / ".codex" / "config.toml").exists()


@pytest.mark.parametrize("client", ["codex", "claude-code"])
def test_remote_transport_requires_explicit_conversion(client, tmp_path, no_console_script):
    home = tmp_path / "home"
    if client == "codex":
        path = home / ".codex" / "config.toml"
        original = (
            '[mcp_servers.qualiquery]\nurl = "https://example.invalid"\n'
            'bearer_token_env_var = "PRIVATE"\nenabled = false\nenv = { KEEP = "1" }\n'
        )
    else:
        path = home / ".claude.json"
        original = json.dumps({"mcpServers": {"qualiquery": {
            "type": "http", "url": "https://example.invalid", "headers": {"Auth": "PRIVATE"},
            "env": {"KEEP": "1"}, "enabled": False,
        }}})
    path.parent.mkdir(parents=True)
    path.write_bytes(original.encode())
    refused = _install([client], tmp_path)[0]
    assert not refused["ok"] and "--force" in refused["error"] and "PRIVATE" not in refused["error"]
    assert path.read_bytes() == original.encode() and not _backup(path).exists()

    converted = _install([client], tmp_path, force=True)[0]
    assert converted["ok"] and _backup(path).read_bytes() == original.encode()
    text = path.read_text(encoding="utf-8")
    assert "PRIVATE" not in text and "example.invalid" not in text
    if client == "codex":
        entry = tomllib.loads(text)["mcp_servers"]["qualiquery"]
    else:
        entry = json.loads(text)["mcpServers"]["qualiquery"]
        assert entry["type"] == "stdio"
    assert entry["enabled"] is False and entry["env"]["KEEP"] == "1"
    assert entry["command"] == sys.executable and entry["args"][-1] == "mcp"
    assert not _install([client], tmp_path)[0]["changed"]
    report = mcp_install.format_report([converted], scope="user", data_dir=tmp_path, dry_run=False)
    assert "qualiquery mcp-doctor" in report


def test_main_from_args_all_project_scope_skips_user_only_clients(
    tmp_path, capsys, no_console_script
):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    args = _main_parse(
        [
            "mcp-install",
            "--all",
            "--scope",
            "project",
            "--json",
            "--data-dir",
            str(data_dir),
            "--project-dir",
            str(project),
        ]
    )
    code = mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    expected = [
        spec.name for spec in mcp_install.CLIENT_SPECS if "project" in spec.scopes
    ]
    assert code == 0
    assert payload["ok"] is True
    assert [result["client"] for result in payload["clients"]] == expected
    assert all(result["ok"] for result in payload["clients"]), [
        (result["client"], result.get("error")) for result in payload["clients"] if not result["ok"]
    ]
    assert "cline" not in expected
    assert "windsurf" not in expected
    assert "claude-desktop" not in expected
    assert (project / ".mcp.json").is_file()
    assert (project / ".codex" / "config.toml").is_file()
    assert (project / ".gemini" / "settings.json").is_file()
    patch_path = _dsh_patch_path(home)
    assert patch_path.is_file()
    rows = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert rows[-1] == {"insert": [mcp_install.build_dsh_connector_item(data_dir)]}
    _assert_dsh_connector_row(rows[-1]["insert"][0], data_dir=data_dir)
    assert not (home / ".dsh" / "package.json").exists()
    assert not (home / "AppData" / "Local" / "QualiQuery" / "dsh-bundle").exists()
    assert (
        project / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    ).is_file(), "project scope 的 Skill 写项目目录"
    assert not (home / ".agents").exists(), "project scope 不应写 user 级 Skill"
    assert not (home / ".cursor").exists()


def test_main_from_args_uninstall_and_no_skill(tmp_path, capsys, no_console_script):
    home = tmp_path / "home"
    data_dir = tmp_path / "data"
    install_args = _main_parse(
        ["mcp-install", "--client", "gemini", "--json", "--data-dir", str(data_dir)]
    )
    assert mcp_install.main_from_args(install_args, home=home, env={}, platform=PLATFORM) == 0
    capsys.readouterr()
    config = home / ".gemini" / "settings.json"
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert config.is_file() and skill.is_file()

    uninstall_args = _main_parse(
        [
            "mcp-install",
            "--client",
            "gemini",
            "--uninstall",
            "--no-skill",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    code = mcp_install.main_from_args(uninstall_args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["command"] == "uninstall"
    assert payload["clients"][0]["status"] == "uninstalled"
    assert "qualiquery" not in json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
    assert skill.is_file(), "--no-skill 卸载时不应删除 Skill"

# ---------------------------------------------------------------------------
# 审查回归：保留用户自定义字段 / env 覆盖 / DSH Connector CLI 报告
# ---------------------------------------------------------------------------


def test_install_merges_custom_fields_in_json_and_toml(tmp_path, no_console_script):
    home = tmp_path / "home"
    data_dir = tmp_path / "data"
    cm = home / ".claude.json"
    cm.parent.mkdir(parents=True)
    cm.write_text(
        json.dumps(
            {
                "keep": 1,
                "mcpServers": {
                    "other": {"command": "x"},
                    "qualiquery": {
                        "command": "old",
                        "args": ["old"],
                        "timeout": 12345,
                        "disabled": True,
                        "env": {"MY_PROXY": "http://127.0.0.1:9"},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    r = _install(["claude-code"], tmp_path)[0]
    assert r["ok"] is True, r.get("error")
    entry = json.loads(cm.read_text("utf-8"))["mcpServers"]["qualiquery"]
    assert entry["timeout"] == 12345 and entry["disabled"] is True
    assert entry["env"]["MY_PROXY"] == "http://127.0.0.1:9"
    assert entry["env"]["QUALIQUERY_HOME"] == str(data_dir)

    tx = home / ".codex" / "config.toml"
    tx.parent.mkdir(parents=True)
    tx.write_text(
        'model = "x"\n\n[mcp_servers.qualiquery]\n'
        'command = "old"\nargs = ["old"]\nstartup_timeout_sec = 99\n'
        'env = { OLD = "1" }\n',
        encoding="utf-8",
    )
    r = _install(["codex"], tmp_path)[0]
    assert r["ok"] is True, r.get("error")
    doc = tomllib.loads(tx.read_text("utf-8"))
    entry = doc["mcp_servers"]["qualiquery"]
    assert entry["startup_timeout_sec"] == 99 and entry["env"]["OLD"] == "1"
    assert entry["env"]["QUALIQUERY_HOME"] == str(data_dir)
    assert doc["model"] == "x"


def test_copilot_home_and_codex_home_overrides(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    cph = tmp_path / "custom-copilot"
    cdh = tmp_path / "custom-codex"
    cph.mkdir()
    cdh.mkdir()
    env = {"COPILOT_HOME": str(cph), "CODEX_HOME": str(cdh)}
    assert (
        mcp_install.client_config_path(
            "vscode", "user", home=home, project_root=project, env=env, platform=PLATFORM
        )
        == cph / "mcp-config.json"
    )
    assert (
        mcp_install.client_config_path(
            "codex", "user", home=home, project_root=project, env=env, platform=PLATFORM
        )
        == cdh / "config.toml"
    )
    detected = mcp_install.detect_clients(home, env=env, platform=PLATFORM)
    assert "vscode" in detected and "codex" in detected


def test_main_from_args_dsh_connector_json_and_human_report(
    tmp_path, capsys, no_console_script
):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "data"
    patch_path = _dsh_patch_path(home)

    args = _main_parse(
        [
            "mcp-install",
            "--client",
            "dsh",
            "--json",
            "--data-dir",
            str(data_dir),
            "--project-dir",
            str(project),
        ]
    )
    code = mcp_install.main_from_args(args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["command"] == "install"
    assert payload["dsh_patch_path"] == str(patch_path)
    assert "dsh_bundle_dir" not in payload
    assert len(payload["clients"]) == 1
    result = payload["clients"][0]
    assert result["client"] == "dsh"
    assert result["ok"] is True
    assert result["status"] == "installed"
    assert result["config_path"] == str(patch_path)
    assert result["connector_id"] == "mcp-server-qualiquery"
    assert "bundle_dir" not in result and "bundle_files" not in result
    assert "bundle" not in result["next_step"] and "bundle" not in result["note"]
    loaded = yaml.safe_load(patch_path.read_text(encoding="utf-8"))
    assert loaded[-1] == {"insert": [mcp_install.build_dsh_connector_item(data_dir)]}
    _assert_dsh_connector_row(loaded[-1]["insert"][0], data_dir=data_dir)
    assert not (tmp_path / "dsh-bundle").exists()
    assert not (home / "AppData" / "Local" / "QualiQuery" / "dsh-bundle").exists()
    assert not (home / ".dsh" / "package.json").exists()

    human_args = _main_parse(
        [
            "mcp-install",
            "--client",
            "dsh",
            "--data-dir",
            str(data_dir),
            "--project-dir",
            str(project),
        ]
    )
    code = mcp_install.main_from_args(human_args, home=home, env={}, platform=PLATFORM)
    out = capsys.readouterr().out
    assert code == 0
    assert "[无变化] DeepSeek Harness (dsh)" in out
    assert f"配置: {patch_path}（未变）" in out
    assert "下一步: " in out and "连接器" in out and "重启" in out
    for forbidden in ("bundle", "plugin_manager", "install_bundle", "添加插件"):
        assert forbidden not in out

    # CLI 卸载：JSON 中体现 connector 行已从 patch 移除，Skill 一并删除
    uninstall_args = _main_parse(
        [
            "mcp-install",
            "--client",
            "dsh",
            "--uninstall",
            "--json",
            "--data-dir",
            str(data_dir),
            "--project-dir",
            str(project),
        ]
    )
    code = mcp_install.main_from_args(uninstall_args, home=home, env={}, platform=PLATFORM)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["command"] == "uninstall"
    assert payload["dsh_patch_path"] == str(patch_path)
    result = payload["clients"][0]
    assert result["status"] == "uninstalled"
    assert result["mcp"]["action"] == "updated"
    assert result["skill"]["action"] == "removed"
    assert yaml.safe_load(patch_path.read_text(encoding="utf-8")) == []
    assert not (home / ".agents" / "skills" / "qualiquery" / "SKILL.md").exists()
