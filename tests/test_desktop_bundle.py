"""Exercise NSIS input verification without Tauri, PyInstaller or a Windows host."""

from pathlib import Path, PureWindowsPath
from runpy import run_path

import pytest

verify = run_path(str(Path(__file__).resolve().parents[1] / "scripts/check_desktop_bundle.py"))["verify"]
RUNTIME = "qualiquery-runtime"
INSTALLER = "bundle/nsis/QualiQuery_1.2.3_x64-setup.exe"
SIDECAR = "qualiquery-server.exe"
PYTHON_DLL = f"{RUNTIME}/python311.dll"
LIBRARY = f"{RUNTIME}/base_library.zip"
EXTENSION = f"{RUNTIME}/pkg/native.pyd"


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def original(root: Path, key: str) -> Path:
    if key == SIDECAR:
        return root / "apps/desktop/src-tauri/binaries/qualiquery-server-x86_64-pc-windows-msvc.exe"
    if key.startswith("web-dist/"):
        return root / "apps/web/dist" / key.removeprefix("web-dist/")
    return root / "dist/qualiquery-server" / key


@pytest.fixture
def bundle(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "project with spaces"
    profile = root / "dist/desktop-preview/target/release"
    write(root / "apps/desktop/src-tauri/tauri.conf.json", b'{"version":"1.2.3"}')
    write(profile / INSTALLER, b"MZinstaller")
    write(profile / "qualiquery-desktop.exe", b"MZdesktop")
    resources = {
        "web-dist/index.html": b"<html>",
        "web-dist/assets/main.js": b"main()",
        PYTHON_DLL: b"MZpython",
        LIBRARY: b"PKlibrary",
        EXTENSION: b"MZmodule",
        f"{RUNTIME}/pkg/py.typed": b"",
        f"{RUNTIME}/pkg.dist-info/REQUESTED": b"",
        SIDECAR: b"MZserver",
    }
    commands = []
    for key, data in resources.items():
        write(original(root, key), data)
        write(profile / key, data)
        # A separate copy lets us distinguish a stale NSIS source from a stale target.
        source = root / "NSIS inputs" / key
        write(source, data)
        flag = "/a " if key != LIBRARY else ""
        commands.append(f'  File {flag}"/oname={PureWindowsPath(key)}" "{source}"')
    write(profile / "nsis/x64/installer.nsi", "\r\n".join(commands).encode("utf-8-sig"))
    return root, profile


def test_nested_resources_and_empty_python_markers(bundle):
    verify(*bundle)


@pytest.mark.parametrize("key", [PYTHON_DLL, LIBRARY])
def test_runtime_requires_python_and_stdlib(bundle, key):
    root, profile = bundle
    original(root, key).unlink()
    with pytest.raises(RuntimeError, match="Desktop Python runtime missing"):
        verify(root, profile)


@pytest.mark.parametrize("key", ["web-dist/index.html", "web-dist/assets/main.js"])
def test_incomplete_web_build(bundle, key):
    root, profile = bundle
    original(root, key).unlink()
    with pytest.raises(RuntimeError, match="Web build missing"):
        verify(root, profile)


@pytest.mark.parametrize("key", [PYTHON_DLL, LIBRARY, EXTENSION, "web-dist/assets/main.js", SIDECAR])
def test_empty_payload_rejected_even_when_copies_match(bundle, key):
    root, profile = bundle
    for file in (original(root, key), root / "NSIS inputs" / key, profile / key):
        file.write_bytes(b"")
    with pytest.raises(RuntimeError, match="Stale or empty bundle input") as error:
        verify(root, profile)
    assert key in str(error.value)


@pytest.mark.parametrize("copy", ["source", "profile"])
@pytest.mark.parametrize("key", [EXTENSION, "web-dist/index.html", SIDECAR])
def test_rejects_stale_resource_copy(bundle, copy, key):
    root, profile = bundle
    folder = root / "NSIS inputs" if copy == "source" else profile
    (folder / key).write_bytes(b"MZstale")
    with pytest.raises(RuntimeError, match="Stale or empty bundle input") as error:
        verify(root, profile)
    assert key in str(error.value)


def test_missing_runtime_mapping(bundle):
    root, profile = bundle
    script = profile / "nsis/x64/installer.nsi"
    lines = script.read_text(encoding="utf-8-sig").splitlines()
    script.write_text("\n".join(line for line in lines if "native.pyd" not in line), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Missing NSIS inputs") as error:
        verify(root, profile)
    assert EXTENSION in str(error.value)


@pytest.mark.parametrize(
    ("destination", "message"),
    [
        ("web-dist/assets/main.js", "Duplicate NSIS output"),
        ("_up_/web-dist/index.html", "Unexpected bundled files"),
        (
            "_up_/_up_/_up_/dist/qualiquery-server/qualiquery-runtime/python311.dll",
            "Unexpected bundled files",
        ),
        ("web-dist/assets/old.js", "Unexpected bundled files"),
        ("qualiquery-runtime/obsolete.dll", "Unexpected bundled files"),
    ],
)
def test_duplicate_or_obsolete_nsis_destination(bundle, destination, message):
    root, profile = bundle
    with (profile / "nsis/x64/installer.nsi").open("a", encoding="utf-8") as script:
        script.write(f'\nFile "/oname={destination}" "{profile / SIDECAR}"\n')
    with pytest.raises(RuntimeError, match=message) as error:
        verify(root, profile)
    assert destination in str(error.value)


@pytest.mark.parametrize("key", [INSTALLER, "qualiquery-desktop.exe", SIDECAR])
def test_invalid_executable_header(bundle, key):
    root, profile = bundle
    (profile / key).write_bytes(b"invalid")
    if key == SIDECAR:
        original(root, key).write_bytes(b"invalid")
        (root / "NSIS inputs" / key).write_bytes(b"invalid")
    with pytest.raises(RuntimeError, match="Invalid Windows executable"):
        verify(root, profile)
