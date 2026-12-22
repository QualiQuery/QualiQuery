"""打包瘦身的回归守卫。

这些用例盯的是「安装包体积」这件产能回退的东西：

1. 验证码求解器不许再把 numpy 拖进来（numpy 会带 20MB OpenBLAS）；
2. 广电名录适配器不许在 import 阶段就拉住 openpyxl（改为可选依赖 + 延迟导入）；
3. ``pyproject.toml`` 里 numpy / openpyxl 不许回到默认依赖。

用子进程做 import 探测，避免被同一次 pytest 会话里其它模块的 ``sys.modules`` 干扰。
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _imports_in_clean_process(*modules: str, probe: str) -> bool:
    code = "\n".join(
        [
            "import sys",
            *[f"import {name}" for name in modules],
            f"print({probe!r} in sys.modules)",
        ]
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        check=True,
    )
    return completed.stdout.strip().endswith("True")


def test_captcha_solvers_do_not_pull_in_numpy():
    assert _imports_in_clean_process(
        "qualiquery.captcha.slider",
        "qualiquery.captcha.aj_puzzle",
        probe="numpy",
    ) is False


def test_nrta_adapter_does_not_import_openpyxl_eagerly():
    assert _imports_in_clean_process("qualiquery.adapters.nrta_radio_tv", probe="openpyxl") is False


def test_missing_openpyxl_surfaces_a_readable_error(monkeypatch: pytest.MonkeyPatch):
    from qualiquery.adapters.nrta_radio_tv import parse_roster_xlsx
    from qualiquery.net.transport import SourceUnavailable

    # sys.modules 里放 None 会让 ``import openpyxl`` 直接抛 ImportError，
    # 等价于"装的是精简版、没带这个可选依赖"。
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    with pytest.raises(SourceUnavailable) as excinfo:
        parse_roster_xlsx(b"whatever")
    assert "openpyxl" in str(excinfo.value)
    assert "pip install openpyxl" in str(excinfo.value)


def test_pyproject_keeps_the_heavy_or_unnecessary_deps_out():
    data = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    required = " ".join(data["project"]["dependencies"]).lower()
    optional = " ".join(
        spec for group in data["project"]["optional-dependencies"].values() for spec in group
    ).lower()

    assert "numpy" not in required, "numpy 已不再被源码使用，别把它放回默认依赖"
    assert "openpyxl" not in required, "openpyxl 应为可选依赖（extra xlsx）"
    assert "openpyxl" in optional, "dev/xlsx extra 仍要能装上 openpyxl，测试才跑得起来"
