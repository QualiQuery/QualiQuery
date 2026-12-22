"""把设计定稿的 /brand/icon.svg 渲染成 1024px PNG，供 `tauri icon` 生成全平台图标。

为什么不直接用 PIL 读 SVG：Pillow 不解 SVG；用 Chromium 渲染能保证与网页里
看到的图形、抗锯齿、配色完全一致（图标不一致的根因就是"网页用 svg、桌面用了另一套手搓图"）。
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(r"E:\QualiQuery")
SVG = ROOT / "apps" / "web" / "public" / "brand" / "icon.svg"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".probe" / "icon-1024.png"

html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
  html,body{{margin:0;padding:0;background:transparent;}}
  #wrap{{width:1024px;height:1024px;display:grid;place-items:center;}}
  svg{{width:1024px;height:1024px;display:block;}}
</style></head>
<body><div id="wrap">{SVG.read_text(encoding='utf-8')}</div></body></html>
"""

with sync_playwright() as pw:
    # 用系统 Edge：Playwright 自带的 Chromium 未必下载过，而 Edge 在这台机器上一定有
    try:
        browser = pw.chromium.launch(channel="msedge")
    except Exception:
        browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1024, "height": 1024}, device_scale_factor=1)
    page.set_content(html)
    page.wait_for_timeout(300)
    page.locator("#wrap").screenshot(path=str(OUT), omit_background=True)
    browser.close()

print("rendered", OUT, OUT.stat().st_size, "bytes")
