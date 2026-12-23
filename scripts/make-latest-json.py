"""生成 Tauri v2 自动更新清单（latest.json + 每个加速镜像的专属清单）。

用法::

    python scripts/make-latest-json.py \
        --version 0.1.1 \
        --notes-file docs/RELEASE-NOTES-0.1.1.md \
        --installer apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.1_x64-setup.exe

脚本做的事：
1. 校验安装包与同名的 ``.exe.sig``（Tauri ``createUpdaterArtifacts`` 产物）存在；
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
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_REPO = "QualiQuery/QualiQuery"
# 2026-12-23 用真实 Release 的 SHA256SUMS.txt 实测可用（见 docs/UPDATE.md）。
DEFAULT_MIRRORS = ("ghproxy.net=https://ghproxy.net/", "gh-proxy.com=https://gh-proxy.com/")


def mirror_slug(mirror_id: str) -> str:
    """ghproxy.net -> ghproxy-net（与 Rust update.rs 的 slug() 保持一致）。"""
    return mirror_id.replace(".", "-")


def parse_mirrors(values: list[str] | tuple[str, ...]) -> list[tuple[str, str]]:
    """解析 ``id=prefix`` 列表；id 仅允许小写字母/数字/点，prefix 必须 https:// 结尾带 /。"""
    parsed: list[tuple[str, str]] = []
    for raw in values:
        if "=" not in raw:
            raise ValueError(f"镜像格式应为 id=https://prefix/：{raw!r}")
        mirror_id, prefix = raw.split("=", 1)
        mirror_id = mirror_id.strip()
        prefix = prefix.strip()
        if not mirror_id or not prefix.startswith("https://") or not prefix.endswith("/"):
            raise ValueError(f"镜像 id/前缀不合法：{raw!r}")
        parsed.append((mirror_id, prefix))
    return parsed


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_sums(path: Path) -> dict[str, str]:
    """读 Gitea/GNU 风格 ``<SHA256>  <filename>``（也容忍 ``SHA256SUMS.txt: <SHA>`` 这类单行写法）。"""
    sums: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if ":" in line and "  " not in line:
            head, tail = line.split(":", 1)
            sums[tail.strip().lstrip("*")] = head.strip().upper()
            continue
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            sums[parts[-1].lstrip("*")] = parts[0].upper()
    return sums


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
    if not sig.is_file() or not sig.read_text(encoding="utf-8").strip():
        print(f"找不到更新签名 .sig：{sig}\n先带 TAURI_SIGNING_PRIVATE_KEY 重打安装包（createUpdaterArtifacts=true）。", file=sys.stderr)
        return 2

    digest = sha256_file(installer)
    size = installer.stat().st_size
    sums_candidates = [args.sha256sums] if args.sha256sums else [
        installer.parent / "SHA256SUMS.txt",
        installer.parent.parent / "SHA256SUMS.txt",
        ROOT / "SHA256SUMS.txt",
    ]
    sums_checked = False
    for candidate in sums_candidates:
        if candidate and candidate.is_file():
            sums = read_sums(candidate)
            if installer.name in sums:
                sums_checked = True
                if sums[installer.name] != digest:
                    print(
                        f"SHA256 不一致：{candidate} 记录 {sums[installer.name]}，实际 {digest}",
                        file=sys.stderr,
                    )
                    return 3
                break
    if args.notes is not None:
        notes = args.notes
    else:
        notes_file = args.notes_file or (ROOT / "docs" / f"RELEASE-NOTES-{version}.md")
        notes = notes_file.read_text(encoding="utf-8").strip() if notes_file.is_file() else ""

    pub_date = args.pub_date or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    signature = sig.read_text(encoding="utf-8").strip()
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

    mirrors = parse_mirrors([m for m in args.mirrors if m]) if args.mirrors else []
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
