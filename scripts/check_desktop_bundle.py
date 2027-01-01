"""Check Windows installer inputs against the built UI and frozen server. Does not install anything."""

import argparse
import json
import re
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "apps/desktop/src-tauri"


def verify(root: Path, profile: Path) -> None:
    desktop = root / "apps/desktop/src-tauri"
    version = json.loads((desktop / "tauri.conf.json").read_text(encoding="utf-8"))["version"]
    web = root / "apps/web/dist"
    installer = profile / "bundle/nsis" / f"QualiQuery_{version}_x64-setup.exe"
    script = (profile / "nsis/x64/installer.nsi").read_text(encoding="utf-8-sig")
    expected = {f"web-dist/{p.relative_to(web).as_posix()}": p for p in web.rglob("*") if p.is_file()}
    if "web-dist/index.html" not in expected or not any(k.endswith(".js") for k in expected):
        raise RuntimeError("Web build missing")
    expected["qualiquery-server.exe"] = desktop / "binaries/qualiquery-server-x86_64-pc-windows-msvc.exe"
    mapped = {}
    for dest, src in re.findall(r'File\s+(?:/a\s+)?"/oname=([^"]+)"\s+"([^"]+)"', script):
        key = PureWindowsPath(dest).as_posix()
        if key in mapped:
            raise RuntimeError(f"Duplicate NSIS output: {key}")
        mapped[key] = Path(src)
    if missing := expected.keys() - mapped.keys():
        raise RuntimeError(f"Missing NSIS inputs: {sorted(missing)}")
    if extra := {key for key in mapped if key.startswith(("web-dist/", "_up_/web-dist/"))} - expected.keys():
        raise RuntimeError(f"Unexpected Web files: {sorted(extra)}")
    for key, path in expected.items():
        data = path.read_bytes()
        if not data or mapped[key].read_bytes() != data or (profile / key).read_bytes() != data:
            raise RuntimeError(f"Stale or empty bundle input: {key}")
    for exe in (installer, profile / "qualiquery-desktop.exe", profile / "qualiquery-server.exe"):
        with exe.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise RuntimeError(f"Invalid Windows executable: {exe.name}")
    print(f"{installer.name}: {len(expected) - 1} Web files and frozen server match NSIS inputs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Check the isolated unsigned preview build")
    args = parser.parse_args()
    target = ROOT / "dist/desktop-preview/target" if args.preview else DESKTOP / "target"
    verify(ROOT, target / "release")
