"""生成 README 用的演示 GIF：/entity 输入 → 等待 → 结果滚动。

用 Playwright 连续截帧，再用 PIL 合成 GIF（不依赖 ffmpeg）。
"""

from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

OUT_DIR = Path(r"E:\QualiQuery\docs\screenshots")
FRAMES: list[bytes] = []


async def snap(page, pause: int = 350) -> None:
    await page.wait_for_timeout(pause)
    FRAMES.append(await page.screenshot(type="png"))


async def main() -> None:
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="msedge")
        context = await browser.new_context(
            viewport={"width": 1200, "height": 760},
            device_scale_factor=1,
            locale="zh-CN",
            color_scheme="dark",
        )
        page = await context.new_page()
        page.set_default_timeout(30000)
        await page.goto("http://127.0.0.1:8000/entity", wait_until="domcontentloaded")
        await snap(page, 2600)

        box = page.locator("input").first
        await box.click()
        for ch in "腾讯":
            await box.type(ch, delay=120)
            await snap(page, 260)
        await snap(page, 200)

        await page.keyboard.press("Enter")
        await snap(page, 600)
        await snap(page, 900)
        await snap(page, 1200)

        # 等结果：最慢的口径（药监局/专利）要 18–25s，别用固定次数赌
        for _ in range(14):
            await page.wait_for_timeout(2500)
            await snap(page, 0)
            body = await page.inner_text("body")
            if "本次未查询" in body or "未取到" in body or "按类别分布" in body:
                break
        await snap(page, 1800)

        for y in (600, 900, 1200):
            await page.mouse.wheel(0, y)
            await snap(page, 800)
        await browser.close()

    # 合成 GIF：首帧停久一点，其余 2fps
    from PIL import Image

    images = []
    for raw in FRAMES:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        images.append(im.resize((960, 608), Image.LANCZOS))

    out = OUT_DIR / "demo.gif"
    durations = [1600] + [420] * (len(images) - 2) + [1400]
    images[0].save(
        out,
        save_all=True,
        append_images=images[1:],
        duration=durations[: len(images)],
        loop=0,
        optimize=True,
    )
    print(f"frames={len(images)} size={out.stat().st_size / 1024:.0f}KB -> {out}")


asyncio.run(main())
