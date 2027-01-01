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
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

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


def signed_release(tmp_path, algorithm=b"ED", version_field=b"\tversion:0.1.1"):
    """每次生成临时签名，私钥只留在内存中，脚本照常从临时桌面配置读公钥。"""
    mod = load_manifest_script()
    mod.ROOT = tmp_path
    installer = tmp_path / "QualiQuery_0.1.1_x64-setup.exe"
    installer.write_bytes(b"nsis-test-fixture")
    key = Ed25519PrivateKey.generate()
    key_id = b"12345678"
    public = b"Ed" + key_id + key.public_key().public_bytes_raw()
    encoded = base64.b64encode(b"untrusted comment: test\n" + base64.b64encode(public) + b"\n")
    config = tmp_path / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"plugins": {"updater": {"pubkey": encoded.decode("ascii")}}}), encoding="utf-8")

    data = installer.read_bytes()
    signature = key.sign(hashlib.blake2b(data).digest() if algorithm == b"ED" else data)
    comment = f"timestamp:1\tfile:{installer.name}".encode() + version_field
    lines = [
        b"untrusted comment: test",
        base64.b64encode(algorithm + key_id + signature),
        b"trusted comment: " + comment,
        base64.b64encode(key.sign(signature + comment)),
    ]
    sig = installer.with_suffix(".exe.sig")
    sig.write_bytes(base64.b64encode(b"\n".join(lines) + b"\n") + b"\n")
    return mod, installer, sig


@pytest.mark.parametrize("algorithm", [b"ED", b"Ed"])
def test_manifest_script_builds_standard_entries_and_mirrors(tmp_path, algorithm):
    mod, installer, sig = signed_release(tmp_path, algorithm)
    sig_text = sig.read_text("ascii").strip()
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


@pytest.mark.parametrize("case", [
    "wrong_installer", "wrong_key", "key_id", "unknown_algorithm", "trusted_comment", "comment_signature",
    "comment_header", "damaged", "empty", "version", "filename", "missing_config",
])
def test_manifest_rejects_invalid_signed_inputs_before_writing(tmp_path, case):
    mod, installer, sig = signed_release(tmp_path)
    version = "0.1.1"
    config = tmp_path / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
    if case == "wrong_installer":
        installer.write_bytes(b"other build")
    elif case == "missing_config":
        config.unlink()
    elif case == "wrong_key":
        # 保留公钥 ID，验证时仍必须使用公钥本身。
        obj = json.loads(config.read_bytes())
        public = b"Ed12345678" + Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        encoded = base64.b64encode(b"untrusted comment: test\n" + base64.b64encode(public))
        obj["plugins"]["updater"]["pubkey"] = encoded.decode("ascii")
        config.write_text(json.dumps(obj), encoding="utf-8")
    elif case == "version":
        version = "0.1.2"
    elif case == "filename":
        installer = installer.rename(tmp_path / "other.exe")
    elif case == "empty":
        sig.write_bytes(b"\n")
    elif case == "damaged":
        sig.write_bytes(b"invalid base64!")
    else:
        lines = base64.b64decode(sig.read_bytes()).splitlines()
        if case == "trusted_comment":
            lines[2] = lines[2].replace(b"timestamp:1", b"timestamp:2")
        elif case == "comment_header":
            lines[2] = lines[2].removeprefix(b"trusted comment: ")
        elif case == "comment_signature":
            lines[3] = base64.b64encode(bytes(64))
        else:
            packet = base64.b64decode(lines[1])
            lines[1] = base64.b64encode(b"XX" + packet[2:] if case == "unknown_algorithm" else b"ED00000000" + packet[10:])
        sig.write_bytes(base64.b64encode(b"\n".join(lines)))
    out = tmp_path / "out"
    code = mod.main(["--version", version, "--installer", str(installer), "--sig", str(sig), "--out-dir", str(out)])
    assert code == 2
    assert not out.exists()


@pytest.mark.parametrize("text", [None, "", "malformed", "0" * 64 + "  other.exe", "duplicate", "mismatch"])
def test_manifest_requires_explicit_sums_to_identify_installer(tmp_path, text):
    mod, installer, _ = signed_release(tmp_path)
    digest = hashlib.sha256(installer.read_bytes()).hexdigest()
    entry = f"{digest}  {installer.name}\n"
    (tmp_path / "SHA256SUMS.txt").write_text(entry, encoding="ascii")
    sums = tmp_path / "explicit.txt"
    if text == "duplicate":
        text = entry * 2
    elif text == "mismatch":
        text = f"{'0' * 64}  {installer.name}\n"
    if text is not None:
        sums.write_text(text, encoding="ascii")
    out = tmp_path / "out"
    code = mod.main(["--version", "0.1.1", "--installer", str(installer), "--sha256sums", str(sums),
                     "--out-dir", str(out)])
    assert code == 3
    assert not out.exists()


@pytest.mark.parametrize("invalid", [
    "mirror=http://example.com/", "mirror=https:///", "../bad=https://example.com/",
    "other=https://example.com/?x=1/", "other=https://example.com:70000/", "mirror-net=https://other.com/",
])
def test_mirrors_are_all_checked_before_first_write(tmp_path, invalid):
    mod, installer, _ = signed_release(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "latest.json").write_bytes(b"existing file")
    code = mod.main(["--version", "0.1.1", "--installer", str(installer), "--out-dir", str(out),
                     "--mirrors", "mirror.net=https://mirror.net/", invalid])
    assert code == 2
    assert {p.name: p.read_bytes() for p in out.iterdir()} == {"latest.json": b"existing file"}


@pytest.mark.parametrize("field", [b"", b"\tversion:0.1.1\tversion:0.1.1"])
def test_signed_version_is_required_and_unique(tmp_path, field):
    cfg = json.loads((ROOT / "apps/desktop/src-tauri/tauri.conf.json").read_bytes())
    assert cfg["plugins"]["updater"]["requireSignedVersion"] is True
    mod, installer, _ = signed_release(tmp_path, version_field=field)
    out = tmp_path / "out"
    assert mod.main(["--version", "0.1.1", "--installer", str(installer), "--out-dir", str(out)]) == 2
    assert not out.exists()
