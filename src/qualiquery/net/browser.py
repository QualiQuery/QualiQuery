"""L2「Cookie 桥」：用真浏览器过一次 JS/WAF 挑战，把算出来的 cookie 交回 HTTP 客户端。

为什么必须这样分工（DESIGN §5.2）：
- ``curl_cffi`` 能伪装 TLS/JA3，但**不执行 JS**，而瑞数/创宇盾的 cookie 是 JS 算出来的；
- 反过来全走浏览器太贵（单实例 80–150MB、启动 1–3s），一次查询里 5 个请求都开浏览器不现实。

所以：浏览器算一次 cookie，之后所有请求回到毫秒级 HTTP。
Playwright 是 optional extra，没装就明确报错，不静默降级。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("qualiquery.browser")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class BrowserUnavailable(RuntimeError):
    """没有 Playwright / 没有浏览器内核。"""


@dataclass(slots=True)
class BridgeResult:
    cookies: dict[str, str] = field(default_factory=dict)
    html: str = ""
    final_url: str = ""


#: 尝试顺序：系统 Edge → 系统 Chrome → Playwright 自带内核。
#: 自带内核没装（``playwright install`` 常被墙卡住）时，前两个通道仍然可用。
CHANNELS: tuple[str | None, ...] = ("msedge", "chrome", None)


async def _launch(pw, *, headless: bool):
    """按 ``CHANNELS`` 顺序挑一个能起来的浏览器。"""
    last_error: Exception | None = None
    for channel in CHANNELS:
        try:
            browser = await pw.chromium.launch(
                headless=headless,
                channel=channel,
                args=["--disable-blink-features=AutomationControlled"],
            )
            log.info("浏览器就绪：channel=%s", channel or "bundled-chromium")
            return browser
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
    raise BrowserUnavailable(f"没有可用的浏览器内核：{last_error}")


async def bridge(
    url: str,
    *,
    wait_ms: int = 6000,
    headless: bool = True,
    ready_selector: str | None = None,
) -> BridgeResult:
    """打开页面、等挑战算完，返回 cookie 与最终 HTML。"""
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover
        raise BrowserUnavailable(
            "未安装 Playwright：pip install 'qualiquery[browser]' 并执行 playwright install chromium"
        ) from exc

    async with async_playwright() as pw:
        browser = await _launch(pw, headless=headless)
        try:
            context = await browser.new_context(
                user_agent=USER_AGENT,
                locale="zh-CN",
                viewport={"width": 1440, "height": 900},
            )
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if ready_selector:
                try:
                    await page.wait_for_selector(ready_selector, timeout=wait_ms)
                except Exception:  # noqa: BLE001
                    log.debug("等待选择器超时：%s", ready_selector)
            await page.wait_for_timeout(wait_ms)
            html = await page.content()
            cookies = {c["name"]: c["value"] for c in await context.cookies()}
            final_url = page.url
            log.info("Cookie 桥完成：%s -> %s，cookies=%s 个", url, final_url, len(cookies))
            return BridgeResult(cookies=cookies, html=html, final_url=final_url)
        finally:
            await browser.close()


async def bridge_cookies(url: str, **kwargs) -> dict[str, str]:
    return (await bridge(url, **kwargs)).cookies


@dataclass(slots=True)
class PageSession:
    """一个已经过完 JS 挑战、可以继续在页面里跑脚本的会话。"""

    page: Any
    context: Any
    final_url: str = ""

    async def cookies(self) -> dict[str, str]:
        return {c["name"]: c["value"] for c in await self.context.cookies()}


@asynccontextmanager
async def page_session(
    url: str,
    *,
    wait_ms: int = 6000,
    headless: bool = True,
    ready_js: str | None = "() => !!window.jQuery",
    ready_selector: str | None = None,
    device_scale_factor: float | None = None,
) -> AsyncIterator[PageSession]:
    """打开页面、等挑战算完，**把页面留在手里**（L2 的第二种用法）。

    ``bridge()`` 只交 cookie；但有些站点（海关信用公示平台）的 XHR 还要由页面里的
    瑞数脚本现算一个动态查询参数，cookie 交出去也复现不了。这时只能把请求放进页面
    上下文里发——本函数就是那种「页面会话」。
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover
        raise BrowserUnavailable(
            "未安装 Playwright：pip install 'qualiquery[browser]' 并执行 playwright install chromium"
        ) from exc

    async with async_playwright() as pw:
        browser = await _launch(pw, headless=headless)
        try:
            kwargs: dict[str, Any] = {
                "user_agent": USER_AGENT,
                "locale": "zh-CN",
                "viewport": {"width": 1440, "height": 900},
            }
            if device_scale_factor:
                kwargs["device_scale_factor"] = device_scale_factor
            context = await browser.new_context(**kwargs)
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if ready_js:
                try:
                    await page.wait_for_function(ready_js, timeout=max(wait_ms, 15_000))
                except Exception as exc:  # noqa: BLE001
                    log.debug("等待页面就绪脚本超时：%s", exc)
            if ready_selector:
                try:
                    await page.wait_for_selector(ready_selector, timeout=wait_ms)
                except Exception:  # noqa: BLE001
                    log.debug("等待选择器超时：%s", ready_selector)
            await page.wait_for_timeout(wait_ms)
            log.info("页面会话就绪：%s -> %s", url, page.url)
            yield PageSession(page=page, context=context, final_url=page.url)
        finally:
            await browser.close()
