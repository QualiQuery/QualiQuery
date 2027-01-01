"""Run a deterministic visual smoke audit against a local QualiQuery server."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

BASE = "http://127.0.0.1:8000"
ROUTES = [
    ("login", "/login"),
    ("quick", "/quick"),
    ("quick-miit", "/quick/miit"),
    ("console", "/console"),
    ("jobs", "/jobs"),
    ("history", "/history"),
    ("sources", "/sources"),
    ("settings", "/settings"),
    ("entity", "/entity/baidu.com"),
    ("not-found", "/this-page-does-not-exist"),
]


async def main() -> int:
    from playwright.async_api import async_playwright

    out_dir = Path("docs/screenshots/ui-audit")
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {"base": BASE, "routes": [], "summary": {}}
    async with async_playwright() as pw:
        browser = None
        for channel in ("msedge", "chrome", None):
            try:
                browser = await pw.chromium.launch(headless=True, channel=channel, args=["--disable-gpu"])
                break
            except Exception:
                pass
        if browser is None:
            print("no browser available", file=sys.stderr)
            return 2
        try:
            for viewport_name, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
                context = await browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN")
                for name, route in ROUTES:
                    page = await context.new_page()
                    console_errors: list[str] = []
                    page_errors: list[str] = []
                    bad_responses: list[str] = []
                    page.on("console", lambda message, errors=console_errors: errors.append(message.text) if message.type == "error" else None)
                    page.on("pageerror", lambda error, errors=page_errors: errors.append(str(error)))
                    page.on("response", lambda response, errors=bad_responses: errors.append(f"{response.status} {response.url}") if response.status >= 500 else None)
                    entry: dict[str, object] = {"viewport": viewport_name, "route": route}
                    try:
                        response = await page.goto(BASE + route, wait_until="domcontentloaded", timeout=20_000)
                        await page.wait_for_timeout(1_500)
                        entry["status"] = response.status if response else None
                        entry["title"] = await page.title()
                        entry["text_head"] = (await page.locator("body").inner_text())[:240].replace("\n", " | ")
                        entry["scroll_width"] = await page.evaluate("document.documentElement.scrollWidth")
                        entry["client_width"] = await page.evaluate("document.documentElement.clientWidth")
                        entry["horizontal_overflow"] = bool(
                            (await page.evaluate("document.documentElement.scrollWidth"))
                            > (await page.evaluate("document.documentElement.clientWidth")) + 2
                        )
                        entry["console_errors"] = console_errors
                        entry["page_errors"] = page_errors
                        entry["bad_responses"] = bad_responses
                        await page.screenshot(path=str(out_dir / f"{viewport_name}-{name}.png"), full_page=True)
                    except Exception as exc:
                        entry["error"] = f"{type(exc).__name__}: {exc}"
                    report["routes"].append(entry)
                    await page.close()
                await context.close()
        finally:
            await browser.close()
    entries = report["routes"]
    assert isinstance(entries, list)
    failures = [
        item
        for item in entries
        if item.get("error") or item.get("horizontal_overflow") or item.get("page_errors") or item.get("bad_responses")
    ]
    report["summary"] = {"checked": len(entries), "failures": len(failures), "ok": not failures}
    Path("docs/screenshots/ui-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    if failures:
        print(json.dumps(failures, ensure_ascii=False, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))