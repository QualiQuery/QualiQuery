"""守门：任何会进 git 的文本文件都不许带 UTF-8 BOM。

为什么需要它：Windows PowerShell 的 `Set-Content -Encoding utf8` 会写 BOM，
而 BOM 会让 `pip install -e .` 报 `Invalid statement (at line 1, column 1)`——
pytest 全绿也发现不了，只有安装/打包时才炸。这个仓库已经因此坏过两次。

用法：`pytest tests/test_no_bom.py`（CI 也会跑）。
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    "data",
    "target",
    "dist",
    "dist-demo",
    "build",
    "web-dist",
    ".pytest_cache",
    ".ruff_cache",
    ".probe",
    "tmp_ref",
    "tmp_build",
    "tmp_dist",
}

EXTENSIONS = {
    ".py",
    ".toml",
    ".md",
    ".yml",
    ".yaml",
    ".json",
    ".css",
    ".ts",
    ".vue",
    ".ps1",
    ".bat",
    ".spec",
    ".txt",
}


def _candidates(root: Path = ROOT) -> list[Path]:
    out: list[Path] = []
    for folder, dirs, files in os.walk(root):
        # 不进入临时构建目录。仓库本身位于 /tmp 时仍应检查源码。
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith((".tmp", "tmp_", "pip-build-"))]
        out.extend(Path(folder) / name for name in files if Path(name).suffix.lower() in EXTENSIONS)
    return out


def test_scan_in_temporary_checkout(tmp_path):
    for folder in ("src", ".tmp", "apps/web/dist", "apps/web/node_modules"):
        path = tmp_path / folder / "file.ts"
        path.parent.mkdir(parents=True)
        path.write_text("test", encoding="utf-8")
    assert _candidates(tmp_path) == [tmp_path / "src/file.ts"]


def test_no_bom_in_text_files():
    bad = [
        str(path.relative_to(ROOT))
        for path in _candidates()
        if path.read_bytes()[:3] == b"\xef\xbb\xbf"
    ]
    assert not bad, (
        "这些文件带 UTF-8 BOM，会导致 pip install 失败：\n  " + "\n  ".join(sorted(bad))
    )


def test_pyproject_parses():
    import tomllib

    raw = (ROOT / "pyproject.toml").read_bytes()
    tomllib.loads(raw.decode("utf-8"))
