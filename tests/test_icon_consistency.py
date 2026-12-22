"""图标一致性守门：桌面图标必须来自设计定稿的 brand/icon.svg。

背景：桌面端曾经用的是另一套手搓图（文档+放大镜），和网页/favicon/侧栏的
「放大镜+四宫格」不一致，装出来像两个产品。现在 icon.ico 由
`python scripts/render-icon.py && pnpm exec tauri icon` 生成。

这条测试只能验"是不是同一套色/同一套几何"，做不了像素级比对，
所以它比对的是：ico 的主色必须出现在 brand/icon.svg 的调色板里。
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "apps" / "web" / "public" / "brand" / "icon.svg"
ICO = ROOT / "apps" / "desktop" / "src-tauri" / "icons" / "icon.ico"
TRAY = ROOT / "apps" / "desktop" / "src-tauri" / "icons" / "tray.png"


def _svg_palette() -> set[tuple[int, int, int]]:
    text = SVG.read_text(encoding="utf-8")
    colors = set()
    for hexcode in re.findall(r"#([0-9A-Fa-f]{6})", text):
        colors.add(tuple(int(hexcode[i : i + 2], 16) for i in (0, 2, 4)))
    return colors


def _dominant(image: Image.Image, top: int = 4) -> list[tuple[int, int, int]]:
    rgba = image.convert("RGBA")
    counts: dict[tuple[int, int, int], int] = {}
    for pixel in rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data") else rgba.getdata():
        if pixel[3] < 200:
            continue
        key = pixel[:3]
        counts[key] = counts.get(key, 0) + 1
    return [color for color, _n in sorted(counts.items(), key=lambda kv: -kv[1])[:top]]


def test_desktop_icon_uses_brand_palette():
    assert SVG.exists(), "缺少 brand/icon.svg"
    palette = _svg_palette()
    assert palette, "brand/icon.svg 里没找到颜色"

    ico = Image.open(ICO)
    ico.size = sorted(ico.info["sizes"])[-1]
    dominant = _dominant(ico.convert("RGBA"))
    matched = [c for c in dominant if c in palette]
    assert matched, f"桌面 icon.ico 的主色 {dominant} 都不在 brand 调色板 {sorted(palette)} 里——图标可能又变成另一套了"


def test_tray_icon_matches_brand():
    palette = _svg_palette()
    tray = Image.open(TRAY).convert("RGBA")
    dominant = _dominant(tray, top=6)
    assert any(c in palette for c in dominant), f"托盘图 {dominant} 与品牌色不一致"
