"""生成 Tauri v2 自动更新清单（latest.json + 每个加速镜像的专属清单）。

用法::

    python scripts/make-latest-json.py \
        --version 0.1.1 \
        --notes-file docs/RELEASE-NOTES-0.1.1.md \
        --installer apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.1_x64-setup.exe

脚本做的事：
1. 用桌面配置中的公钥校验安装包和 minisign 的可信注释。
2. 若安装包旁有 ``SHA256SUMS.txt`` 且列出了该文件，核对 SHA256；
3. 写 ``dist/update/latest.json``：清单内容与官方 release 资产一致，URL 指向 GitHub 直连；
4. 为每个 ``--mirrors`` 里的前缀写 ``latest-<slug>.json``：同样内容，但 URL 换成
   ``<镜像前缀><GitHub URL>``，这样「检查清单」和「下载安装包」走同一个镜像；
5. 打印各清单 URL 与 SHA256，供发布时核对。

平台键同时写 ``windows-x86_64-nsis`` 与 ``windows-x86_64``（Tauri 先找带 bundle type 的键，
再回退到通用键），两份指向同一安装包/签名。签名是 minisign 对**整个安装包**的签名，
客户端安装前由 ``tauri-plugin-updater`` 用内嵌公钥验证；只改清单 URL 不会破坏验签。

产物目录（dist/update）不进 git；发布时把 latest*.json、安装包、.sig 一起上传到 Release。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_REPO = "QualiQuery/QualiQuery"
# 2026-12-23 用真实 Release 的 SHA256SUMS.txt 实测可用（见 docs/UPDATE.md）。
DEFAULT_MIRRORS = ("ghproxy.net=https://ghproxy.net/", "gh-proxy.com=https://gh-proxy.com/")


def mirror_slug(mirror_id: str) -> str:
    """ghproxy.net -> ghproxy-net（与 Rust update.rs 的 slug() 保持一致）。"""
    return mirror_id.replace(".", "-")


def parse_mirrors(values: list[str] | tuple[str, ...]) -> list[tuple[str, str]]:
    """镜像名限小写字母、数字、短横线与点，不允许重名或输出文件名冲突。"""
    parsed: list[tuple[str, str]] = []
    slugs = set()
    for raw in values:
        if "=" not in raw:
            raise ValueError(f"镜像格式应为 id=https://prefix/：{raw!r}")
        mirror_id, prefix = raw.split("=", 1)
        mirror_id = mirror_id.strip()
        prefix = prefix.strip()
        url = urlsplit(prefix)
        slug = mirror_slug(mirror_id)
        if (
            not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", mirror_id)
            or slug in slugs
            or not prefix.startswith("https://")
            or not prefix.endswith("/")
            or not url.hostname
            or url.username is not None
            or url.port == 0
            or re.search(r"[\s\\?#\x00-\x1f\x7f]", prefix)
        ):
            raise ValueError(f"镜像 id/前缀不合法：{raw!r}")
        slugs.add(slug)
        parsed.append((mirror_id, prefix))
    return parsed


def verify_signature(installer: Path, data: bytes, signature: str, version: str) -> None:
    """核对 Tauri 的两层 Base64 封装和 minisign 的文件签名、可信注释签名。"""
    config = ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
    pubkey = json.loads(config.read_bytes())["plugins"]["updater"]["pubkey"]
    if not isinstance(pubkey, str):
        raise ValueError("更新公钥格式错误")
    public_lines = base64.b64decode(pubkey.strip(), validate=True).splitlines()
    lines = base64.b64decode(signature, validate=True).splitlines()
    if len(public_lines) != 2 or not public_lines[0].startswith(b"untrusted comment: "):
        raise ValueError("更新公钥格式错误")
    if len(lines) != 4 or not lines[0].startswith(b"untrusted comment: ") or not lines[2].startswith(b"trusted comment: "):
        raise ValueError("更新签名格式错误")
    public = base64.b64decode(public_lines[1], validate=True)
    packet = base64.b64decode(lines[1], validate=True)
    if len(public) != 42 or public[:2] != b"Ed" or len(packet) != 74 or packet[:2] not in (b"Ed", b"ED"):
        raise ValueError("不支持的 minisign 算法或长度错误")
    if packet[2:10] != public[2:10]:
        raise ValueError("更新签名与配置公钥的 ID 不匹配")
    key = Ed25519PublicKey.from_public_bytes(public[10:])
    key.verify(packet[10:], hashlib.blake2b(data).digest() if packet[:2] == b"ED" else data)
    comment = lines[2].removeprefix(b"trusted comment: ")
    key.verify(base64.b64decode(lines[3], validate=True), packet[10:] + comment)
    # 只生成新版客户端可以接受的清单，禁止未绑定版本或字段重复的签名。
    expected = {"file": installer.name, "version": version}
    for field in comment.decode("utf-8").split("\t"):
        name, separator, value = field.partition(":")
        if name in {"file", "version"}:
            if not separator or name not in expected or value != expected.pop(name):
                raise ValueError(f"签名中的 {name} 重复或与目标版本或文件名不符")
    if "version" in expected:
        raise ValueError("更新签名未绑定版本号")


def read_sums(path: Path) -> dict[str, str]:
    """支持 GNU 校验单和 SHA256: filename，拒绝无效行以及重复文件名。"""
    sums: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64})(?::\s*|\s+)\*?(.+)", line)
        if not match or match[2] in sums:
            raise ValueError(f"校验单格式错误或文件名重复 {path}")
        sums[match[2]] = match[1].upper()
    return sums


def check_sums(installer: Path, digest: str, explicit: Path | None) -> bool:
    candidates = [explicit] if explicit else [
        installer.parent / "SHA256SUMS.txt",
        installer.parent.parent / "SHA256SUMS.txt",
        ROOT / "SHA256SUMS.txt",
    ]
    for path in candidates:
        if explicit is None and not path.is_file():
            continue
        expected = read_sums(path).get(installer.name)
        if expected is None:
            continue
        if expected != digest:
            raise ValueError(f"SHA256 不一致，{path} 记录 {expected}，实际 {digest}")
        return True
    if explicit:
        raise ValueError(f"校验单 {explicit} 中没有 {installer.name}")
    return False


def release_url(repo: str, tag: str, filename: str) -> str:
    return f"https://github.com/{repo}/releases/download/{tag}/{filename}"


def build_manifest(
    *,
    version: str,
    notes: str,
    pub_date: str,
    signature: str,
    download_url: str,
    sha256: str,
) -> dict:
    """Tauri v2 static 清单。sha256 是附加审计字段（Tauri 反序列化会忽略未知字段）。"""
    platform = {"signature": signature.strip(), "url": download_url, "sha256": sha256}
    return {
        "version": version.lstrip("v"),
        "notes": notes,
        "pub_date": pub_date,
        "platforms": {
            "windows-x86_64-nsis": dict(platform),
            "windows-x86_64": dict(platform),
        },
    }


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 QualiQuery 的 Tauri updater 清单")
    parser.add_argument("--version", required=True, help="版本号，例如 0.1.1 或 v0.1.1")
    parser.add_argument("--installer", type=Path, help="NSIS 安装包路径；默认在 target/release/bundle/nsis 下找")
    parser.add_argument("--sig", type=Path, help=".sig 路径；默认 <installer>.sig")
    parser.add_argument("--notes-file", type=Path, help="Release 说明 Markdown；默认 docs/RELEASE-NOTES-<ver>.md")
    parser.add_argument("--notes", default=None, help="直接给清单 notes（优先于 notes-file）")
    parser.add_argument("--tag", default=None, help="GitHub tag；默认 v<version>")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist" / "update")
    parser.add_argument(
        "--mirrors",
        nargs="*",
        default=list(DEFAULT_MIRRORS),
        help="镜像列表 id=https://prefix/；传空字符串则只生成直连清单",
    )
    parser.add_argument("--pub-date", default=None, help="ISO8601 UTC；默认当前时间")
    parser.add_argument("--sha256sums", type=Path, help="SHA256SUMS.txt；默认找安装包的同级/上级/仓库根")
    args = parser.parse_args(argv)

    version = args.version.lstrip("v")
    tag = args.tag or f"v{version}"
    bundle_dir = ROOT / "apps" / "desktop" / "src-tauri" / "target" / "release" / "bundle" / "nsis"
    installer = args.installer or (bundle_dir / f"QualiQuery_{version}_x64-setup.exe")
    sig = args.sig or installer.with_name(installer.name + ".sig")

    if not installer.is_file():
        print(f"找不到安装包：{installer}", file=sys.stderr)
        return 2
    if not sig.is_file():
        print(f"找不到更新签名 .sig：{sig}", file=sys.stderr)
        return 2
    try:
        mirrors = parse_mirrors([m for m in args.mirrors if m])
        signature = sig.read_text(encoding="ascii").strip()
        if not signature:
            raise ValueError(f"更新签名为空 {sig}")
        # 签名和 SHA256 必须对应同一份安装包字节。
        data = installer.read_bytes()
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    digest = hashlib.sha256(data).hexdigest().upper()
    size = len(data)
    try:
        sums_checked = check_sums(installer, digest, args.sha256sums)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 3
    try:
        verify_signature(installer, data, signature, version)
    except (OSError, ValueError, KeyError, TypeError, InvalidSignature) as exc:
        print(f"安装包或可信注释验签失败，请检查签名和更新公钥。{exc}", file=sys.stderr)
        return 2

    if args.notes is not None:
        notes = args.notes
    else:
        notes_file = args.notes_file or (ROOT / "docs" / f"RELEASE-NOTES-{version}.md")
        notes = notes_file.read_text(encoding="utf-8").strip() if notes_file.is_file() else ""

    pub_date = args.pub_date or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    direct_url = release_url(args.repo, tag, installer.name)
    out_dir: Path = args.out_dir

    direct_manifest = build_manifest(
        version=version,
        notes=notes,
        pub_date=pub_date,
        signature=signature,
        download_url=direct_url,
        sha256=digest,
    )
    write_json(out_dir / "latest.json", direct_manifest)

    written = [out_dir / "latest.json"]

    for mirror_id, prefix in mirrors:
        # 与 Python 生成的清单同构，只是下载 URL 前加了镜像前缀。
        manifest = build_manifest(
            version=version,
            notes=notes,
            pub_date=pub_date,
            signature=signature,
            download_url=prefix + direct_url,
            sha256=digest,
        )
        path = out_dir / f"latest-{mirror_slug(mirror_id)}.json"
        write_json(path, manifest)
        written.append(path)

    print(f"installer : {installer}")
    print(f"size      : {size} bytes ({size / 1048576:.2f} MiB)")
    print("minisign  : installer and trusted comment OK")
    print(f"sha256    : {digest}")
    print(f"sha check : {'against SHA256SUMS.txt: OK' if sums_checked else 'no matching SHA256SUMS.txt entry (skipped)'}")
    print(f"version   : {version}  tag: {tag}  pub_date: {pub_date}")
    print(f"direct url: {direct_url}")
    print(f"manifests : {len(written)} file(s) in {out_dir}")
    for path in written:
        print(f"  - {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    for mirror_id, prefix in mirrors:
        print(f"  mirror {mirror_id}: {prefix}{direct_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
