"""一次性探针：抓三家官方查询页的可见文本 + 表头，落 UTF-8 文件（临时脚本，可删）。"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

TARGETS = [
    ("mps", "https://beian.mps.gov.cn/#/query/webSearch", "docs/research/shots/mps-official.png"),
    ("mct", "https://zwfw.mct.gov.cn/zwfw/wycx/whscjydw/", "docs/research/shots/mct-official.png"),
    ("nrta", "https://weihu.nrta.gov.cn/col/col35/index.html", "docs/research/shots/nrta-official.png"),
]


async def main() -> None:
    from playwright.async_api import async_playwright

    out: dict[str, dict] = {}
    async with async_playwright() as pw:
        browser = None
        for channel in ("chrome", None):
            try:
                browser = await pw.chromium.launch(
                    headless=True,
                    channel=channel,
                    args=["--disable-blink-features=AutomationControlled", "--disable-gpu", "--hide-scrollbars"],
                )
                break
            except Exception:  # noqa: BLE001
                continue
        if browser is None:
            raise RuntimeError("no browser")
        try:
            ctx = await browser.new_context(viewport={"width": 1560, "height": 1200}, locale="zh-CN")
            page = await ctx.new_page()
            page.set_default_timeout(15000)
            for key, url, shot in TARGETS:
                info: dict = {"url": url, "shot": shot}
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=25000)
                    await page.wait_for_timeout(5000)
                    body = await page.evaluate("() => document.body ? document.body.innerText : ''")
                    info["text"] = body[:6000]
                    info["th"] = await page.evaluate(
                        "() => Array.from(document.querySelectorAll('th')).map(e=>e.innerText.trim())"
                    )
                    info["labels"] = await page.evaluate(
                        "() => Array.from(document.querySelectorAll('label,.el-form-item__label,.form-label,.ant-form-item-label')).map(e=>e.innerText.trim()).filter(Boolean).slice(0,80)"
                    )
                    info["captcha"] = await page.evaluate(
                        """() => {
                          const t = document.body ? document.body.innerText : '';
                          const hits = ['验证码','滑动','拖动','人机','安全验证','captcha','请完成'].filter(k => t.includes(k));
                          const iframes = Array.from(document.querySelectorAll('iframe')).map(f=>f.src).slice(0,10);
                          return {hits, iframes};
                        }"""
                    )
                    Path(shot).parent.mkdir(parents=True, exist_ok=True)
                    await page.screenshot(path=shot)
                except Exception as exc:  # noqa: BLE001
                    info["error"] = f"{type(exc).__name__}: {exc}"
                out[key] = info
        finally:
            await browser.close()
    Path("docs/research/.probe-official.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print("done", list(out))


if __name__ == "__main__":
    try:
        asyncio.run(asyncio.wait_for(main(), timeout=150))
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
