"""自动更新相关：update 配置分组、/api/config 暴露、latest.json 生成脚本。"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import importlib.util
import json
import tempfile
from pathlib import Path

import pytest
import yaml

from qualiquery.core.config import AppConfig, ConfigStore

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "make-latest-json.py"


def load_manifest_script():
    spec = importlib.util.spec_from_file_location("make_latest_json", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_update_defaults_and_roundtrip(tmp_path):
    store = ConfigStore(home=tmp_path)
    assert store.cfg.update.auto_check is True
    assert store.cfg.update.channel == "stable"
    assert store.cfg.update.mirror == "auto"
    assert store.cfg.update.endpoint == ""
    store.save({"update": {"mirror": "ghproxy.net", "endpoint": "https://example.com/updates/latest.json"}})
    raw = yaml.safe_load((tmp_path / "config.yml").read_text("utf-8"))
    assert raw["update"] == {
        "auto_check": True,
        "channel": "stable",
        "mirror": "ghproxy.net",
        "endpoint": "https://example.com/updates/latest.json",
    }
    # 重读仍生效（配置持久化）
    assert ConfigStore(home=tmp_path).cfg.update.mirror == "ghproxy.net"


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"update": {"endpoint": "http://example.com/latest.json"}}, "https://"),
        ({"update": {"mirror": "evil-mirror.example"}}, "mirror"),
        ({"update": {"channel": "beta"}}, "channel"),
        ({"update": {"endpoint": "https://example.com/" + "a" * 500}}, "500"),
    ],
)
def test_update_config_rejects_bad_values(tmp_path, patch, message):
    store = ConfigStore(home=tmp_path)
    with pytest.raises(Exception, match=message):
        store.save(patch)
    # 拒绝后不应留下半截修改
    assert store.cfg.update.endpoint == ""
    assert store.cfg.update.mirror == "auto"


def test_example_config_parses_update_section():
    raw = yaml.safe_load((ROOT / "config.example.yml").read_text("utf-8"))
    cfg = AppConfig(**raw)
    assert cfg.update.auto_check is True
    assert cfg.update.mirror == "auto"
    assert "update" in raw and raw["update"]["channel"] == "stable"


def test_api_config_exposes_update_as_editable():
    from qualiquery.api.routes_meta import get_config

    payload = asyncio.run(get_config(None))
    assert "update" in payload["editable"]
    assert set(payload["config"]["update"]) >= {"auto_check", "channel", "mirror", "endpoint"}


def test_manifest_script_builds_standard_entries_and_mirrors(tmp_path):
    mod = load_manifest_script()
    installer = tmp_path / "QualiQuery_0.1.1_x64-setup.exe"
    installer.write_bytes(b"fake-nsis-bytes-for-test")
    sig = tmp_path / (installer.name + ".sig")
    sig_text = base64.b64encode(b"fake-minisign-signature").decode("ascii")
    sig.write_text(sig_text + "\n", encoding="utf-8")
    sha = hashlib.sha256(installer.read_bytes()).hexdigest().upper()
    (tmp_path / "SHA256SUMS.txt").write_text(f"{sha}  {installer.name}\n", encoding="utf-8")
    out_dir = tmp_path / "out"

    code = mod.main(
        [
            "--version",
            "v0.1.1",
            "--installer",
            str(installer),
            "--sig",
            str(sig),
            "--notes",
            "修复与自动更新",
            "--pub-date",
            "2026-12-23T12:00:00Z",
            "--out-dir",
            str(out_dir),
            "--mirrors",
            "ghproxy.net=https://ghproxy.net/",
            "gh-proxy.com=https://gh-proxy.com/",
        ]
    )
    assert code == 0

    direct = json.loads((out_dir / "latest.json").read_text("utf-8"))
    assert direct["version"] == "0.1.1"
    assert direct["notes"] == "修复与自动更新"
    assert direct["pub_date"] == "2026-12-23T12:00:00Z"
    for key in ("windows-x86_64-nsis", "windows-x86_64"):
        entry = direct["platforms"][key]
        assert entry["signature"] == sig_text
        assert entry["sha256"] == sha
        assert entry["url"] == (
            "https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.1/"
            "QualiQuery_0.1.1_x64-setup.exe"
        )

    mirror = json.loads((out_dir / "latest-ghproxy-net.json").read_text("utf-8"))
    assert mirror["platforms"]["windows-x86_64"]["url"].startswith(
        "https://ghproxy.net/https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.1/"
    )
    assert mirror["platforms"]["windows-x86_64"]["signature"] == sig_text
    assert (out_dir / "latest-gh-proxy-com.json").is_file()
    # 只有直连 + 两个镜像，没有多余清单
    assert sorted(p.name for p in out_dir.glob("*.json")) == [
        "latest-gh-proxy-com.json",
        "latest-ghproxy-net.json",
        "latest.json",
    ]


def test_manifest_script_rejects_sha_mismatch(tmp_path):
    mod = load_manifest_script()
    installer = tmp_path / "QualiQuery_9.9.9_x64-setup.exe"
    installer.write_bytes(b"tampered")
    (tmp_path / (installer.name + ".sig")).write_text("c2ln\n", encoding="utf-8")
    (tmp_path / "SHA256SUMS.txt").write_text(f"{'0' * 64}  {installer.name}\n", encoding="utf-8")
    code = mod.main(
        [
            "--version",
            "9.9.9",
            "--installer",
            str(installer),
            "--out-dir",
            str(tmp_path / "out"),
            "--mirrors",
        ]
    )
    assert code == 3
    assert not (tmp_path / "out" / "latest.json").exists()


def test_manifest_script_missing_sig_is_error(tmp_path):
    mod = load_manifest_script()
    installer = tmp_path / "QualiQuery_9.9.9_x64-setup.exe"
    installer.write_bytes(b"x")
    code = mod.main(["--version", "9.9.9", "--installer", str(installer), "--out-dir", str(tmp_path / "out")])
    assert code == 2


def test_mirror_slug_matches_rust_side():
    mod = load_manifest_script()
    assert mod.mirror_slug("ghproxy.net") == "ghproxy-net"
    assert mod.mirror_slug("gh-proxy.com") == "gh-proxy-com"
    parsed = mod.parse_mirrors(["ghproxy.net=https://ghproxy.net/"])
    assert parsed == [("ghproxy.net", "https://ghproxy.net/")]
    with pytest.raises(ValueError):
        mod.parse_mirrors(["ghproxy.net=http://ghproxy.net/"])


def test_manifest_script_sums_parser_tolerates_prefix_line():
    mod = load_manifest_script()
    text = f"{'A' * 64}: x.exe\n{'B' * 64}  y.exe\n"
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "SHA256SUMS.txt"
        path.write_text(text, encoding="utf-8")
        sums = mod.read_sums(path)
    assert sums["x.exe"] == "A" * 64
    assert sums["y.exe"] == "B" * 64
