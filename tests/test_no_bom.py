"""守门：任何会进 git 的文本文件都不许带 UTF-8 BOM。

为什么需要它：Windows PowerShell 的 `Set-Content -Encoding utf8` 会写 BOM，
而 BOM 会让 `pip install -e .` 报 `Invalid statement (at line 1, column 1)`——
pytest 全绿也发现不了，只有安装/打包时才炸。这个仓库已经因此坏过两次。

用法：`pytest tests/test_no_bom.py`（CI 也会跑）。
"""

from __future__ import annotations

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


def _candidates() -> list[Path]:
    out: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        # 任何以 tmp 开头的目录都是本地产物（tmp_ref / tmp_build / tmp_verify…）
        if any(part.startswith("tmp") for part in path.parts):
            continue
        if path.suffix.lower() not in EXTENSIONS:
            continue
        out.append(path)
    return out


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
