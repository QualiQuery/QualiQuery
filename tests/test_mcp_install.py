"""`qualiquery mcp-install` 的契约测试（只在 tmp_path 中读写，不碰真实用户配置）。

覆盖：
- 包内 SKILL.md 与仓库真源一致、frontmatter 合法；
- 启动器选择与 env 生成；
- 全部 9 个客户端的 user/project 路径、JSON/TOML 格式与 Skill 路径；
- JSON 顶层键/其它 server 保留、TOML 其它表/键/注释保留；
- 幂等（第二次不重写、不备份）、备份文件内容；
- 损坏或非预期结构不覆盖原文件；
- DSH bundle 文件、package.json、cordis.patch.yml、index.js 与 profile 不被修改；
- dry-run 不创建任何文件；uninstall 与安全删除；
- detect_clients、_parse_args 与 main_from_args；
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from qualiquery import __version__, mcp_install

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


# ---------------------------------------------------------------------------
# 包内 Skill 真源与启动器
# ---------------------------------------------------------------------------


def test_packaged_skill_matches_canonical_and_frontmatter():
    canonical = PROJECT_ROOT / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    packaged = PROJECT_ROOT / "src" / "qualiquery" / "skills" / "qualiquery" / "SKILL.md"
    assert canonical.is_file()
    assert packaged.is_file()
    assert packaged.read_bytes() == canonical.read_bytes()
    assert mcp_install.canonical_skill_path().resolve() == packaged.resolve()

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
# DSH 配置型 bundle
# ---------------------------------------------------------------------------


def test_dsh_install_generates_parseable_bundle_and_skill(tmp_path, monkeypatch, no_console_script):
    home = tmp_path / "home"
    home.mkdir()
    profile = home / ".dsh" / "config.yml"
    profile.parent.mkdir(parents=True)
    profile.write_text("sentinel: true\n", encoding="utf-8")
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
    assert result["status"] == "installed"
    assert result["changed"] is True

    bundle_dir = tmp_path / "userdata" / "dsh-bundle" / "qualiquery-dsh"
    assert result["bundle_dir"] == str(bundle_dir)
    assert result["config_path"] == str(bundle_dir / "cordis.patch.yml")
    assert result["next_step"]
    for needle in ("DSH", "插件", "plugin_manager", "install_bundle", str(bundle_dir)):
        assert needle in result["next_step"]
    assert result["note"]
    assert data_dir.is_dir(), "cordis.patch.yml 的 cwd 必须实际存在"
    assert not (home / ".dsh" / "dsh-bundle").exists()

    expected_files = set(mcp_install.DSH_BUNDLE_FILE_ORDER)
    actual_files = {
        path.relative_to(bundle_dir).as_posix() for path in bundle_dir.rglob("*") if path.is_file()
    }
    assert actual_files == expected_files
    assert result["bundle_files"] == [
        {"path": rel, "action": "created", "changed": True}
        for rel in mcp_install.DSH_BUNDLE_FILE_ORDER
    ]

    package = json.loads((bundle_dir / "package.json").read_text(encoding="utf-8"))
    assert package == {
        "name": "qualiquery-dsh-bundle",
        "version": __version__,
        "private": True,
        "type": "module",
        "main": "./index.js",
        "exports": {".": "./index.js", "./package.json": "./package.json"},
        "files": ["index.js", "cordis.patch.yml", "assets"],
        "dsh": {"bundle": {"patch": "./cordis.patch.yml"}},
    }

    patch = yaml.safe_load((bundle_dir / "cordis.patch.yml").read_text(encoding="utf-8"))
    assert isinstance(patch, list) and len(patch) == 1
    insert = patch[0]["insert"]
    assert [item["id"] for item in insert] == ["qualiquery-mcp", "qualiquery-skill"]
    mcp_item, skill_item = insert
    assert mcp_item["name"] == "@deepseek-ai/dsh-mcp-client"
    server_entry = mcp_install.build_server_entry(data_dir)
    config = mcp_item["config"]
    assert config["serverName"] == "qualiquery"
    assert config["transport"] == "stdio"
    assert config["command"] == server_entry["command"]
    assert config["args"] == server_entry["args"]
    assert config["cwd"] == str(data_dir)
    assert config["env"] == {"QUALIQUERY_HOME": str(data_dir)}
    assert config["failOnStartupError"] is True
    assert config["toolCallTimeoutMs"] == 190000
    assert skill_item == {
        "id": "qualiquery-skill",
        "name": "qualiquery-dsh-bundle",
        "config": {},
    }

    canonical = mcp_install.canonical_skill_path().read_bytes()
    assert (bundle_dir / "assets" / "SKILL.md").read_bytes() == canonical
    skill_dest = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert result["skill_path"] == str(skill_dest)
    assert skill_dest.read_bytes() == canonical

    index_js = (bundle_dir / "index.js").read_text(encoding="utf-8")
    for needle in (
        "ctx.skills.register",
        "export const inject = ['skills']",
        "export const name = 'qualiquery-skill'",
        "new URL('./assets/SKILL.md', import.meta.url)",
        "source: 'bundled'",
        "modelInvocable: true",
        "userInvocable: true",
        "name: 'qualiquery'",
    ):
        assert needle in index_js
    meta, _ = mcp_install.parse_skill_frontmatter(canonical.decode("utf-8"))
    assert f"description: {json.dumps(meta['description'], ensure_ascii=False)}" in index_js

    # 只生成文件，不修改 DSH profile
    assert profile.read_text(encoding="utf-8") == "sentinel: true\n"

    first_files = {
        rel: (bundle_dir / rel).read_bytes() for rel in mcp_install.DSH_BUNDLE_FILE_ORDER
    }

    def _fail_write(*_args, **_kwargs):
        raise AssertionError("幂等 DSH 安装不应重写文件")

    monkeypatch.setattr(mcp_install, "_atomic_write_bytes", _fail_write)
    again = mcp_install.install_clients(
        ["dsh"],
        scope="user",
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
    assert again[0]["bundle_dir"] == str(bundle_dir)
    assert again[0]["next_step"] == result["next_step"]
    for rel, data in first_files.items():
        assert (bundle_dir / rel).read_bytes() == data


def test_dsh_project_scope_copies_skill_to_project_but_bundle_in_user_data(
    tmp_path, no_console_script
):
    home = tmp_path / "home"
    project = tmp_path / "project"
    data_dir = tmp_path / "userdata" / "data"
    results = mcp_install.install_clients(
        ["dsh"],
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
    bundle_dir = tmp_path / "userdata" / "dsh-bundle" / "qualiquery-dsh"
    assert result["bundle_dir"] == str(bundle_dir)
    assert (bundle_dir / "package.json").is_file()
    skill = project / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert result["skill_path"] == str(skill)
    assert skill.read_bytes() == mcp_install.canonical_skill_path().read_bytes()
    assert not (home / ".agents" / "skills" / "qualiquery" / "SKILL.md").exists()


def test_dsh_no_skill_still_generates_complete_bundle(tmp_path, no_console_script):
    home = tmp_path / "home"
    data_dir = tmp_path / "userdata" / "data"
    results = mcp_install.install_clients(
        ["dsh"],
        scope="user",
        home=home,
        project_root=tmp_path / "project",
        data_dir=data_dir,
        install_skill=False,
        env={},
        platform=PLATFORM,
    )
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["skill_path"] is None
    assert result["skill"] is None
    bundle_dir = tmp_path / "userdata" / "dsh-bundle" / "qualiquery-dsh"
    for rel in mcp_install.DSH_BUNDLE_FILE_ORDER:
        assert (bundle_dir / rel).is_file()
    assert not (home / ".agents").exists()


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


def test_uninstall_dsh_removes_bundle_and_skill_but_not_profile(tmp_path, no_console_script):
    home = tmp_path / "home"
    profile = home / ".dsh" / "config.yml"
    profile.parent.mkdir(parents=True)
    profile.write_text("sentinel: true\n", encoding="utf-8")
    data_dir = tmp_path / "userdata" / "data"
    _install(["dsh"], tmp_path, data_dir=data_dir, home=home)
    bundle_dir = tmp_path / "userdata" / "dsh-bundle" / "qualiquery-dsh"
    skill = home / ".agents" / "skills" / "qualiquery" / "SKILL.md"
    assert bundle_dir.is_dir()
    assert skill.is_file()

    results = _uninstall(["dsh"], tmp_path, data_dir=data_dir, home=home)
    result = results[0]
    assert result["ok"] is True, result.get("error")
    assert result["status"] == "uninstalled"
    assert result["changed"] is True
    assert result["bundle_dir"] == str(bundle_dir)
    assert result["mcp"]["action"] == "removed"
    assert result["skill"]["action"] == "removed"
    assert not bundle_dir.exists()
    assert not bundle_dir.parent.exists()
    assert not skill.exists()
    assert not skill.parent.exists()
    assert profile.read_text(encoding="utf-8") == "sentinel: true\n"

    again = _uninstall(["dsh"], tmp_path, data_dir=data_dir, home=home)
    assert again[0]["ok"] is True
    assert again[0]["status"] == "not-installed"
    assert again[0]["changed"] is False
    assert profile.read_text(encoding="utf-8") == "sentinel: true\n"


def test_uninstall_refuses_unverified_dsh_bundle_directory(tmp_path, no_console_script):
    data_dir = tmp_path / "userdata" / "data"
    bundle_dir = tmp_path / "userdata" / "dsh-bundle" / "qualiquery-dsh"
    bundle_dir.mkdir(parents=True)
    (bundle_dir / "package.json").write_text(
        json.dumps({"name": "not-qualiquery"}), encoding="utf-8"
    )
    marker = bundle_dir / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    results = _uninstall(["dsh"], tmp_path, data_dir=data_dir)
    result = results[0]
    assert result["ok"] is False
    assert result["status"] == "error"
    assert "拒绝删除" in result["error"]
    assert bundle_dir.is_dir()
    assert marker.read_text(encoding="utf-8") == "keep"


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
    assert payload["dsh_bundle_dir"]

    args_human = _main_parse(["mcp-install", "--list-clients"])
    code = mcp_install.main_from_args(args_human, home=home, env={}, platform=PLATFORM)
    out = capsys.readouterr().out
    assert code == 0
    assert "支持的 MCP 客户端" in out
    for name in mcp_install.CLIENT_NAMES:
        assert name in out
    assert "已检测到: codex, gemini" in out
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


def test_main_from_args_auto_without_detected_clients_is_noop(tmp_path, capsys, no_console_script):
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
    bundle_dir = home / "AppData" / "Local" / "QualiQuery" / "dsh-bundle" / "qualiquery-dsh"
    assert (bundle_dir / "package.json").is_file()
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
# 审查回归：保留用户自定义字段 / env 覆盖 / DSH symlink 防护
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


def test_dsh_bundle_refuses_nested_symlink_escape(tmp_path, no_console_script):
    home = tmp_path / "home"
    user_root = home / "AppData" / "Local" / "QualiQuery"
    _install(["dsh"], tmp_path, user_data_root=user_root, install_skill=False)
    bundle = user_root / "dsh-bundle" / "qualiquery-dsh"
    assets = bundle / "assets"
    saved = tmp_path / "assets-saved"
    assets.rename(saved)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, assets, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        saved.rename(assets)
        pytest.skip(f"symlink not available: {exc}")
    try:
        r = _install(["dsh"], tmp_path, user_data_root=user_root, install_skill=False)[0]
        assert r["ok"] is False
        assert not (outside / "SKILL.md").exists()
    finally:
        if assets.is_symlink():
            assets.unlink()
        if saved.exists() and not assets.exists():
            saved.rename(assets)
