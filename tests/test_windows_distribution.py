"""Offline checks for the Windows delivery paths, also runnable on Linux CI."""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def test_desktop_layout_and_missing_hashed_assets(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import desktop_server
    import portable_server

    config = json.loads((ROOT / "apps/desktop/src-tauri/tauri.conf.json").read_text("utf-8"))
    assert config["bundle"]["resources"]["../web-dist/"] == "web-dist/"
    runtime = "../../../dist/qualiquery-server/qualiquery-runtime/"
    assert config["bundle"]["resources"][runtime] == "qualiquery-runtime/"
    current = tmp_path / "web-dist"
    legacy = tmp_path / "_up_" / "web-dist"
    monkeypatch.setattr(sys, "executable", str(tmp_path / "qualiquery-server.exe"))
    monkeypatch.setenv("QUALIQUERY_WEB_DIST", str(current))
    for dist in (legacy, current):
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text(
            '<script src="/assets/app.js"></script><link href="/assets/app.css">', encoding="utf-8"
        )
        (dist / "assets/stale.js").touch()
    with pytest.raises(FileNotFoundError):
        desktop_server.resolve_desktop_ui()
    for dist in (legacy, current):
        (dist / "assets/app.js").touch()
        with pytest.raises(FileNotFoundError):
            portable_server.check_web_dist(dist)
        (dist / "assets/app.css").touch()
        portable_server.check_web_dist(dist)
        assert desktop_server.resolve_desktop_ui() == dist.resolve()


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_desktop_browser_mode_uses_private_loopback_socket_and_desktop_profile(tmp_path, monkeypatch, mode):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import desktop_server
    import portable_server

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("QUALIQUERY_HOME", raising=False)
    monkeypatch.delenv("QUALIQUERY_PROFILE", raising=False)
    monkeypatch.setattr(sys, "argv", ["qualiquery-server.exe", "--browser", mode])
    calls = []

    def run(server, *, sockets):
        host, port = sockets[0].getsockname()
        calls.append((host, port, server.open_browser))
        server.started = True

    monkeypatch.setattr(portable_server.PortableServer, "run", run)
    desktop_server.main()
    assert len(calls) == 1
    assert calls[0][0] == "127.0.0.1" and calls[0][1] > 0 and calls[0][2] == (mode == "auto")
    assert Path(os.environ["QUALIQUERY_HOME"]) == tmp_path / "io.qualiquery.desktop"
    assert os.environ["QUALIQUERY_PROFILE"] == "desktop"


def test_desktop_browser_mode_rejects_public_interfaces(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import desktop_server

    monkeypatch.setattr(sys, "argv", ["qualiquery-server.exe", "--browser", "auto", "--host", "0.0.0.0"])
    with pytest.raises(SystemExit) as error:
        desktop_server.main()
    assert error.value.code == 2


def test_portable_xlsx_check_reads_fixture_without_web_or_network(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "portable_server.py"), "--self-test-xlsx"],
        env=dict(os.environ, QUALIQUERY_HOME=str(tmp_path), PYTHONPATH=str(ROOT / "src")),
        input=(ROOT / "tests/fixtures/nrta_roster.xlsx").read_bytes(),
        stdout=subprocess.PIPE,
        cwd=tmp_path,
        check=True,
        timeout=30,
    )
    assert json.loads(result.stdout) == {
        "rows": 5, "as_of": "2025-12-31", "columns": ["license_no", "name", "seq", "uscc"],
    }


def test_portable_index_cli_writes_nrta_rows_offline(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.syspath_prepend(str(ROOT / "tests"))
    monkeypatch.setenv("QUALIQUERY_HOME", str(tmp_path))
    import portable_server
    from test_nrta_radio_tv import FakeNrtaTransport

    from qualiquery.core import db, indexer

    class LocalRoster(FakeNrtaTransport):
        async def aclose(self):
            pass

    async def transport():
        return LocalRoster()

    database = tmp_path / "index.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{database.as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(indexer, "make_transport", transport)
    monkeypatch.setattr(sys, "argv", [
        "QualiQuery.exe", "index", "--source", "nrta_radio_tv", "--params", '{"min_interval":0}',
    ])
    try:
        portable_server.main()
    finally:
        asyncio.run(engine.dispose())
    with closing(sqlite3.connect(database)) as conn:
        rows = conn.execute("SELECT batch FROM index_entries WHERE source_id = 'nrta_radio_tv'").fetchall()
    assert rows == [("nrta:2025-12-31",)] * 5


def test_portable_help_with_redirected_windows_output(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "portable_server.py"), "--help"],
        env=dict(os.environ, PYTHONIOENCODING="cp1252:strict", QUALIQUERY_HOME=str(tmp_path)),
        stdout=subprocess.PIPE,
        cwd=tmp_path,
        check=True,
        timeout=30,
    )
    assert "便携版" in result.stdout.decode("utf-8")
