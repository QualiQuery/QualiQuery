"""稳定截图：Playwright 驱动系统 Edge，自己控制等待与超时。

为什么不用 `msedge --headless=new --screenshot=`：那条命令会等 `load` 事件，
而 QualiQuery 的 SPA 有常驻连接（SSE / 轮询），于是**每次都挂起**，被 DSH 挪到后台。
这里改成 `domcontentloaded` + 固定等待，并给整次操作套一个硬超时，保证一定退出。

用法::

    python scripts/shot.py <url> <out.png> [--width 1560] [--height 1200]
        [--wait 2500] [--full] [--timeout 45] [--click "text=机构速查"]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path


async def shoot(args) -> str:
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = None
        last: Exception | None = None
        for channel in ("msedge", "chrome", None):
            try:
                browser = await pw.chromium.launch(
                    headless=True,
                    channel=channel,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--hide-scrollbars",
                        "--disable-gpu",
                    ],
                )
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
        if browser is None:
            raise RuntimeError(f"没有可用的浏览器内核：{last}")

        try:
            context = await browser.new_context(
                viewport={"width": args.width, "height": args.height},
                device_scale_factor=1,
                locale="zh-CN",
            )
            page = await context.new_page()
            page.set_default_timeout(15000)
            await page.goto(args.url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(args.wait)

            if args.click:
                for selector in args.click:
                    try:
                        await page.click(selector, timeout=4000)
                        await page.wait_for_timeout(800)
                    except Exception:  # noqa: BLE001 — 点击失败不该让截图失败
                        print(f"warn: click 未命中 {selector!r}", file=sys.stderr)

            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(out), full_page=args.full)
            return str(out)
        finally:
            await browser.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("out")
    parser.add_argument("--width", type=int, default=1560)
    parser.add_argument("--height", type=int, default=1200)
    parser.add_argument("--wait", type=int, default=2500, help="domcontentloaded 之后额外等待毫秒")
    parser.add_argument("--full", action="store_true", help="整页截图")
    parser.add_argument("--timeout", type=int, default=45, help="整次操作硬超时（秒）")
    parser.add_argument("--click", action="append", help="截图前要点的选择器，可多次")
    args = parser.parse_args()

    try:
        path = asyncio.run(asyncio.wait_for(shoot(args), timeout=args.timeout))
    except TimeoutError:
        print(f"timeout: 超过 {args.timeout}s 仍未完成", file=sys.stderr)
        raise SystemExit(2) from None
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"ok {path}")


if __name__ == "__main__":
    main()
