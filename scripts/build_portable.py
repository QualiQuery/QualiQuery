"""Build and verify an unsigned local Windows x64 portable candidate, never install it.

Run after pnpm --dir apps/web build and pnpm --dir apps/web demo:build.
Use a Python 3.11 environment from uv sync --locked --extra desktop --extra mcp --extra xlsx.
"""

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import sysconfig
import time
import tomllib
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"

NOTES = """QualiQuery {version}  ·  Windows x64 便携测试版

1. 将整个 ZIP 解压到有写入权限的目录，保留 _internal 文件夹。
2. 双击 QualiQuery.exe。浏览器会打开本机页面，若没有自动打开，请复制终端显示的地址。
3. 在终端输入 q 并按回车退出，或按 Ctrl+C。关闭网页不会停止服务。

只想看示例时，直接打开 Offline-Demo.html。示例全部为虚构数据，无需启动服务。
实际查询仅使用公开来源，需要联网。未命中或未取到不能证明没有资质。
便携版内置广电名录 .xlsx 解析。可在此目录的 PowerShell 运行以下命令联网刷新本地索引。
    .\\QualiQuery.exe index --source nrta_radio_tv
该名录仅覆盖在京中央单位及其直属机构，旧版 .xls 附件会跳过。
此版本未内置浏览器内核，依赖浏览器的部分来源受限。

Web 服务固定绑定 127.0.0.1，默认端口 8000。如端口被占用，以终端显示的地址为准。
MCP HTTP 默认使用 127.0.0.1:16182/mcp，可在「设置 → MCP」查看状态或关闭。
使用 stdio 的客户端可运行 QualiQuery.exe mcp。
运行 QualiQuery.exe mcp-doctor 可离线自检。用 QualiQuery.exe mcp-install --client codex --dry-run 预览配置。
本机配置、历史和缓存位于同级 portable-data 目录。不要将此目录一起分享。
便携版仅使用浏览器界面，没有托盘、自启和应用内更新。更新前先退出并备份 portable-data。

该候选文件没有 Windows 发布者签名。请核对 ZIP 旁的 SHA256SUMS.txt 和可信的交付来源。
"""


def check_xlsx(exe: Path, env: dict[str, str], folder: Path) -> None:
    """Feed the frozen adapter a local, synthetic roster without contacting any source."""
    result = subprocess.run(
        [str(exe), "--self-test-xlsx"],
        input=(ROOT / "tests/fixtures/nrta_roster.xlsx").read_bytes(),
        stdout=subprocess.PIPE,
        check=True,
        cwd=folder,
        env=dict(env, QUALIQUERY_HOME=str(folder / "xlsx-home")),
        timeout=30,
    )
    summary = json.loads(result.stdout)
    if summary != {"rows": 5, "as_of": "2025-12-31", "columns": ["license_no", "name", "seq", "uscc"]}:
        raise RuntimeError(f"Unexpected NRTA roster result: {summary}")
    print("Portable XLSX OK", summary)


def check_web(exe: Path, version: str, env: dict[str, str], folder: Path) -> None:
    """Use a disposable unpacked copy so that no generated data ships in the archive."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def fetch(path: str) -> bytes:
        with client.open(url + path, timeout=2) as response:
            return response.read()

    log = folder / "launch.log"
    with log.open("wb") as stream, subprocess.Popen(
        [str(exe), "--no-browser", "--port", str(port)],
        cwd=folder, env=env, stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT,
    ) as proc:
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    health = json.loads(fetch("/api/health"))
                    break
                except OSError:
                    time.sleep(0.2)
            else:
                raise RuntimeError(f"Web startup failed: {log.read_text('utf-8', errors='replace')[-1500:]}")
            if health.get("version") != version or health.get("status") != "ok" or not health.get("sources"):
                raise RuntimeError(f"Unexpected health response: {health}")
            plan = json.loads(fetch("/api/entity/plan?value=%E9%9D%92%E5%B2%9A&categories=algorithm"))
            if plan["planned"] != 1 or len(plan["tasks"]) != 1 or plan["tasks"][0]["institution"] != "网信办":
                raise RuntimeError(f"Unexpected algorithm filing plan: {plan}")
            print("Algorithm-only plan OK")
            dist = exe.parent / "_internal" / "web-dist"
            index = (dist / "index.html").read_bytes()
            if fetch("/") != index or fetch("/demo") != index:
                raise RuntimeError("Packaged SPA fallback is unavailable")
            for asset in (dist / "assets").glob("*.js"):
                if fetch("/assets/" + asset.name) != asset.read_bytes():
                    raise RuntimeError(f"Invalid asset: {asset}")
            status = json.loads(fetch("/api/config"))["mcp_http"]
            if not status["running"] or status["host"] != "127.0.0.1":
                raise RuntimeError(f"MCP HTTP did not start: {status}")
        finally:
            if proc.poll() is None:
                proc.stdin.write(b"q\n")
                proc.stdin.flush()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
        if proc.returncode:
            raise RuntimeError(f"Portable process returned {proc.returncode}")
    for listener in (port, status["port"]):
        with socket.socket() as probe:
            probe.settimeout(0.3)
            if probe.connect_ex(("127.0.0.1", listener)) == 0:
                raise RuntimeError(f"Port {listener} was not released")
    print("Portable web, demo, MCP HTTP and shutdown OK", health)


def build(out: Path, web_dist: Path, demo: Path) -> None:
    if sysconfig.get_platform() != "win-amd64":
        raise RuntimeError("Use a Windows x64 Python environment")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    if json.loads((WEB / "package.json").read_text("utf-8"))["version"] != version:
        raise ValueError("Web and backend versions differ")
    if not (web_dist / "index.html").is_file() or not list((web_dist / "assets").glob("*.js")):
        raise FileNotFoundError("Build the web application first")
    if not demo.is_file():
        raise FileNotFoundError("Build the offline demo first")
    name = f"QualiQuery-{version}-portable-windows-x64"
    # Keep the original 0.1.5 ZIP immutable. Only the portable launcher was revised.
    if version == "0.1.5":
        name += "-r2"
    out.mkdir(parents=True, exist_ok=True)
    if any((out / target).exists() for target in (name, name + ".zip", "SHA256SUMS.txt")):
        raise FileExistsError(f"Use a fresh output directory: {out}")
    with TemporaryDirectory(prefix="qq-portable-", dir=out) as temp:
        work = Path(temp)
        base = Path(sys.base_prefix)
        # Keep explicitly provided build dependencies available only during analysis.
        build_paths = [str(ROOT / "src"), *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))]
        env = dict(os.environ, TEMP=temp, TMP=temp, QUALIQUERY_HOME=str(work / "build-home"),
                   PYINSTALLER_CONFIG_DIR=str(work / "cache"), PYTHONPATH=os.pathsep.join(build_paths),
                   PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        env["PATH"] = os.pathsep.join([str(base), str(base / "DLLs"), str(base / "Library/bin"), env["PATH"]])
        subprocess.run([
            sys.executable, "-m", "PyInstaller", str(ROOT / "scripts/qualiquery-server.spec"),
            "--distpath", str(work / "dist"), "--workpath", str(work / "build"), "--log-level", "WARN",
            "--", "--portable", "--web-dist", str(web_dist),
        ], check=True, cwd=work, env=env)
        package = work / "dist" / "QualiQuery"
        ui = package / "_internal" / "web-dist"
        for file in web_dist.rglob("*"):
            if file.is_file() and (ui / file.relative_to(web_dist)).read_bytes() != file.read_bytes():
                raise ValueError(f"Packaged asset differs from {file}")
        (package / "使用说明.txt").write_text(NOTES.format(version=version), "utf-8-sig")
        shutil.copyfile(ROOT / "LICENSE", package / "LICENSE.txt")
        shutil.copyfile(demo, package / "Offline-Demo.html")
        archive = work / f"{name}.zip"
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as zipped:
            for file in sorted(package.rglob("*")):
                if file.is_file():
                    zipped.write(file, Path(name) / file.relative_to(package))
        verify = work / "验证 portable"
        with ZipFile(archive) as zipped:
            zipped.extractall(verify)
        exe = verify / name / "QualiQuery.exe"
        # Do not let a dev venv or the source tree hide a missing runtime DLL or module.
        env.pop("PYTHONPATH")
        env.pop("PYTHONHOME", None)
        env.pop("QUALIQUERY_HOME")
        windows = os.environ["SystemRoot"]
        env["PATH"] = os.pathsep.join([windows + r"\System32", windows])
        check_xlsx(exe, env, work)
        subprocess.run([sys.executable, str(ROOT / "scripts/mcp_smoke.py"), "--sidecar", str(exe)],
                       check=True, cwd=work, env=env)
        subprocess.run([str(exe), "mcp-doctor", "--json"], check=True, cwd=work, env=env, timeout=150)
        data = exe.parent / "portable-data"
        data.mkdir()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            (data / "config.yml").write_text(f"mcp:\n  port: {sock.getsockname()[1]}\n", encoding="utf-8")
        check_web(exe, version, env, work)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest().upper()
        package.rename(out / name)
        archive.rename(out / archive.name)
        (out / "SHA256SUMS.txt").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        print(out / archive.name, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New or empty delivery directory")
    parser.add_argument("--web-dist", type=Path, default=WEB / "dist")
    parser.add_argument("--demo", type=Path, default=WEB / "dist-demo/index.html")
    args = parser.parse_args()
    build(args.out.resolve(), args.web_dist.resolve(), args.demo.resolve())
