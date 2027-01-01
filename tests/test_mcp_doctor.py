"""Check both the actual installed launcher and diagnostic failure paths."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from qualiquery import __version__, mcp_doctor, mcp_install


def test_doctor_real_cli_ignores_invalid_config_and_exercises_all_adapters(tmp_path):
    pytest.importorskip("mcp")
    home = tmp_path / "用户配置"
    home.mkdir()
    config = home / "config.yml"
    config.write_text("invalid: [", encoding="utf-8")
    env = dict(
        os.environ,
        QUALIQUERY_HOME=str(home),
        PYTHONIOENCODING="utf-8",
        TEMP=str(tmp_path),
        TMP=str(tmp_path),
        TMPDIR=str(tmp_path),
    )
    result = subprocess.run(
        [sys.executable, "-m", "qualiquery.main", "mcp-doctor", "--json"],
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    report = json.loads(result.stdout)
    assert report["ok"] and report["transport"] == "stdio"
    assert report["protocol_version"] and report["server_version"] == __version__
    assert set(report["tools"]) >= {
        "quali_entity",
        "quali_query",
        "quali_batch",
        "quali_sources",
        "quali_institutions",
        "quali_plan",
        "quali_demo",
    }
    assert report["institutions"] > 0 and report["categories"] > 0
    from qualiquery.adapters.registry import all_sources

    assert report["sources"] == len(all_sources()) > 0
    assert report["demo"] is True
    assert config.read_text(encoding="utf-8") == "invalid: ["
    assert list(home.iterdir()) == [config]
    assert not list(tmp_path.glob("qualiquery-doctor-*"))
    assert str(tmp_path) not in result.stdout


def test_frozen_doctor_uses_same_executable(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    entry = mcp_install.build_server_entry(tmp_path)
    assert entry["command"] == sys.executable
    assert entry["args"] == ["mcp"]
    assert entry["env"]["QUALIQUERY_HOME"] == str(tmp_path)


def test_missing_dependency_returns_nonzero_and_a_fix(capsys, monkeypatch):
    from qualiquery.main import main

    monkeypatch.setitem(sys.modules, "mcp.client.session", None)
    with pytest.raises(SystemExit) as exc:
        main(["mcp-doctor", "--json"])
    assert exc.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False and report["stage"] == "dependency"
    assert "qualiquery[mcp]" in report["error"]


def test_doctor_times_out_and_cleans_up_child_home(capsys, monkeypatch):
    pytest.importorskip("mcp")
    homes = []

    def stalled_server(home):
        from pathlib import Path

        homes.append(Path(home))
        return {
            "command": sys.executable,
            "args": ["-c", "import sys; sys.stdin.read()"],
            "env": mcp_install.server_env(home),
        }

    monkeypatch.setattr(mcp_doctor, "build_server_entry", stalled_server)
    assert mcp_doctor.run_doctor(as_json=True, timeout=0.5) == 1
    report = json.loads(capsys.readouterr().out)
    assert "超过" in report["error"]
    assert homes and not homes[0].exists()


@pytest.mark.parametrize("problem", ["missing", "unsafe", "demo"])
def test_doctor_rejects_bad_metadata_and_demo(problem, monkeypatch, capsys):
    session = pytest.importorskip("mcp.client.session")
    from unittest.mock import AsyncMock

    client = AsyncMock()
    client.initialize.return_value = SimpleNamespace(
        server_info=SimpleNamespace(name="qualiquery", version=__version__), protocol_version="test"
    )
    client.list_tools.return_value = SimpleNamespace(
        tools=[
            SimpleNamespace(name=name, annotations=SimpleNamespace(read_only_hint=problem != "unsafe"))
            for name in mcp_doctor._REQUIRED
            if problem != "missing" or name != "quali_plan"
        ]
    )
    client.call_tool.side_effect = [
        SimpleNamespace(is_error=False, structured_content={"tool": name, "ok": True, **data})
        for name, data in [
            ("quali_institutions", {"items": [{}], "categories": {"algorithm": "算法"}}),
            ("quali_sources", {"items": [{}]}),
            ("quali_demo", {"demo": False}),
        ]
    ]
    mocked_session = AsyncMock()
    mocked_session.__aenter__.return_value = client
    monkeypatch.setattr(session, "ClientSession", lambda *args: mocked_session)
    monkeypatch.setattr(mcp_install, "_launcher_command", lambda: (sys.executable, ["-c", "pass"]))
    assert mcp_doctor.run_doctor(as_json=True) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == ("quali_demo" if problem == "demo" else "tools/list")
    if problem == "missing":
        assert report["missing_tools"] == ["quali_plan"]


def test_doctor_error_does_not_expose_paths(tmp_path, monkeypatch, capsys):
    pytest.importorskip("mcp")
    monkeypatch.setattr(mcp_install, "_launcher_command", lambda: (str(tmp_path / "private.exe"), []))
    assert mcp_doctor.run_doctor() == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "launch" in captured.err and "private.exe" not in captured.err
