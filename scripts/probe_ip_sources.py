"""知识产权两个口径的入口探测（软著 / 专利）。

用途：把 ``docs/research/ip-sources.md`` 里的"实测"结论**可复现**地重跑一遍。
不破解任何鉴权、不逆签名，只描述公开入口的实际状态。

用法::

    # 各家入口现在什么状态（要登录 / 有没有验证码 / 通不通）
    python scripts/probe_ip_sources.py check

    # 真的按企业全称查一次专利公布公告，并打印结果（走适配器本体）
    python scripts/probe_ip_sources.py epub "腾讯科技（深圳）有限公司"

判定口径与 DESIGN 一致：能不能**不登录、不过人工验证码**地按名称查。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

PROBES: tuple[tuple[str, str, str], ...] = (
    # (标签, URL, 说明)
    ("软著·公告页（软件）", "https://www.ccopyright.com.cn/index.php?com=com_noticeQuery&method=softwareList&optionid=1221", ""),
    ("软著·登记公告查询", "https://register.ccopyright.com.cn/publicInquiry.html?type=softList", ""),
    ("专利·检索及分析系统", "https://pss-system.cponline.cnipa.gov.cn/", ""),
    ("专利·公布公告", "http://epub.cnipa.gov.cn/Index", ""),
    ("专利·公共服务平台", "https://ggfw.cnipa.gov.cn/", ""),
    ("专利·权属信息查询", "https://ggfw.cnipa.gov.cn/qsxxcx/", ""),
    ("专利·权利人图谱", "https://ggfw.cnipa.gov.cn/qlrtp/", ""),
    ("专利·数据资源系统", "https://ipdps.cnipa.gov.cn/", ""),
)


async def _open(url: str, *, headless: bool, wait_ms: int):
    """返回 (最终 URL, 正文前 400 字, cookies 名)。"""
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=headless,
            channel="msedge",
            args=["--disable-blink-features=AutomationControlled", "--hide-scrollbars"],
        )
        try:
            ctx = await browser.new_context(
                user_agent=UA, viewport={"width": 1440, "height": 900}, locale="zh-CN"
            )
            page = await ctx.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            except Exception as exc:  # noqa: BLE001
                return url, f"<导航失败 {type(exc).__name__}>", []
            await page.wait_for_timeout(wait_ms)
            try:
                body = await page.evaluate("document.body ? document.body.innerText : ''")
            except Exception:  # noqa: BLE001
                body = ""
            names = [c["name"] for c in await ctx.cookies()]
            return page.url, (body or "")[:400], names
        finally:
            await browser.close()


def _verdict(url: str, body: str) -> str:
    text = body.replace("\n", " ")
    low = url.lower()
    if any(k in low for k in ("oauth2/authorize", "user/login", "login.html", "#/login")):
        return "需登录（已跳登录页）"
    # 只认真正的停机文案；"网站维护：xx" 这种运维署名不算
    if any(k in text for k in ("升级维护", "系统维护中", "服务器正在", "暂停服务")):
        return "页面维护中（无数据）"
    if "疑似攻击行为" in text or "访问被拦截" in text:
        return "WAF 拦截（UA/无头特征）"
    if "统一身份认证" in text:
        return "需登录（统一身份认证）"
    if not url or url == "about:blank":
        return "跳转被拦（无头特征，需 --headed 复核）"
    if not text.strip():
        return "空页面（很可能是 JS 挑战未通过）"
    return "可访问"


async def check(headless: bool) -> None:
    print(f"{'入口':<18} {'判定':<22} 最终 URL")
    print("-" * 100)
    for label, url, _note in PROBES:
        final, body, cookies = await _open(url, headless=headless, wait_ms=6000)
        verdict = _verdict(final, body)
        print(f"{label:<18} {verdict:<22} {final[:70]}")
        if verdict.startswith("可访问"):
            snippet = " ".join(body.split())[:120]
            print(f"{'':<18} cookies={cookies[:3]} | {snippet}")
    print("-" * 100)
    print("提示：瑞数动态防护的站点用 headless 会 412/空页（这是检测，不是站点挂了）；")
    print("      headless 不能过 ≠ 需要登录。加 --headed 再跑一次可区分两者。")
    print("      epub（专利公布公告）例外：headless **能**过，但需要至少两次导航；")
    print("      本脚本只 goto 一次，所以这里显示空页面。用 `epub <企业全称>` 子命令验证。")


async def epub(term: str) -> None:
    from qualiquery.adapters.base import LookupContext
    from qualiquery.adapters.patent import PatentAnnouncementAdapter
    from qualiquery.core.normalize import parse_target

    adapter = PatentAnnouncementAdapter()
    ctx = LookupContext(target=parse_target(term), transport=None)  # type: ignore[arg-type]
    try:
        drafts = await adapter.lookup(ctx)
    except Exception as exc:  # noqa: BLE001
        print(f"{type(exc).__name__}: {exc}")
        raise SystemExit(1) from exc
    print(f"{term} → {len(drafts)} 条")
    for d in drafts:
        print(f"  {d.license_no_raw} | {d.status} | {d.issued_at} | {(d.scope or '')[:60]}")
        print(
            f"    总页数={d.payload.get('total_pages')} 每页={d.payload.get('page_size')} "
            f"关键词命中量级={d.payload.get('keyword_hit_estimate')}"
        )
    if not drafts:
        print("  （负证据：源站明确无结果）")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_check = sub.add_parser("check", help="逐入口探活")
    p_check.add_argument("--headed", action="store_true", help="用可见窗口（能过瑞数）")
    p_epub = sub.add_parser("epub", help="按企业全称查专利公布公告")
    p_epub.add_argument("term")
    args = parser.parse_args()

    if args.cmd == "check":
        asyncio.run(asyncio.wait_for(check(headless=not args.headed), timeout=600))
    else:
        asyncio.run(asyncio.wait_for(epub(args.term), timeout=300))


if __name__ == "__main__":
    main()
