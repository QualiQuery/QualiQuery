"""国家药监局「数据查询」站点的页内查询客户端。

### 为什么只能用页面内查询

裸请求 ``datasearch.nmpa.gov.cn`` 是 **412**（瑞数动态防护，响应体里带
``<meta id="13JnD7t9MzWf" content="…">`` 与 ``NfBCSins2OywS`` cookie）。用 ``bridge()``
拿到 cookie 之后，**JSON 接口过了 412 但被应用层签名挡回**：

    GET /datasearch/data/nmpadata/search?itemId=…&isSenior=N&searchValue=…&pageNum=1&pageSize=10
    → 200 {"code":500,"data":null,"message":"sign or timestamp is empty"}

也就是说除了瑞数 cookie，还要带 ``sign``（md5）、``timestamp``、``token`` 三个头，
签名由站点 ``js/ajax.js`` / ``js/util.js``（jsjiami v6 混淆）算出来。

**本模块不去复刻那个签名**（那是破解防护），而是把请求放回它自己的页面里执行：
页面上 ``pajax.hasTokenGet(api.queryList, {...})`` 是站点给自家前端用的公开查询函数，
签名由站点 JS 自己算。等价于"用户在这张页面的搜索框里敲了一次字"，
只是省掉了点鼠标。实测返回真实数据，见 ``tests/fixtures/nmpa_device_search.json``。

代价是每次查询都要起一次浏览器（1–3 s 启动 + 挑战计算），这也是
``nmpa_device.requires`` 里写 ``BROWSER`` 的原因。
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("qualiquery.adapters.nmpa_device.page")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

HOME = "https://datasearch.nmpa.gov.cn/datasearch/home-index.html#category=ylqx"

# 站点全局对象就绪的判据：api / pajax 都由页面脚本挂到 window 上
_READY_JS = "() => typeof window.pajax !== 'undefined' && typeof window.api !== 'undefined'"

_QUERY_JS = """async (args) => {
    try {
        const r = await pajax.hasTokenGet(api.queryList, {
            itemId: args.itemId,
            isSenior: 'N',
            searchValue: args.keyword,
            pageNum: args.pageNum,
            pageSize: args.pageSize,
        });
        return {ok: true, body: (r && r.data) || null};
    } catch (e) {
        return {ok: false, error: String(e)};
    }
}"""


class PageUnavailable(RuntimeError):
    """没有 Playwright / 没有浏览器内核 / 页面起不来。"""


async def query_list(
    item_id: str,
    keyword: str,
    *,
    page_num: int = 1,
    page_size: int = 10,
    channel: str | None = None,
    wait_ms: int = 6000,
    ready_timeout_ms: int = 30000,
    retries: int = 2,
) -> dict[str, Any]:
    """在药监局数据查询页内执行一次 ``api.queryList``，返回站点原始 JSON 信封。

    返回形如 ``{"code":200,"data":{"total":N,"pageSize":…,"list":[…],"pageNum":1},"message":None}``。

    瑞数挑战偶尔会让首枪拿不到信封（页面刚换文档时动态 cookie 还没铺开，``pajax`` 把失败
    吞成 ``data: null``）。实测**原地重试没用，重新导航一次才有用**，所以每次重试都重走
    ``home`` 并等网络静默。默认重试两次。
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover
        raise PageUnavailable(
            "未安装 Playwright：pip install 'qualiquery[browser]' 并执行 playwright install chromium"
        ) from exc

    attempts = max(1, retries + 1)
    last_error = ""

    async with async_playwright() as pw:
        browser = None
        launch_error: Exception | None = None
        # 与 net/browser.py 同口径：优先系统 Edge/Chrome，最后才用 bundled chromium
        for ch in ([channel] if channel else ["msedge", "chrome", None]):
            try:
                browser = await pw.chromium.launch(
                    headless=True,
                    channel=ch,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                log.debug("nmpa 页内查询使用 channel=%s", ch or "bundled-chromium")
                break
            except Exception as exc:  # noqa: BLE001
                launch_error = exc
                continue
        if browser is None:
            raise PageUnavailable(f"没有可用的浏览器内核：{launch_error}")

        try:
            context = await browser.new_context(
                user_agent=USER_AGENT, locale="zh-CN", viewport={"width": 1440, "height": 900}
            )
            page = await context.new_page()
            await page.goto(HOME, wait_until="domcontentloaded", timeout=45_000)
            try:
                await page.wait_for_function(_READY_JS, timeout=ready_timeout_ms)
            except Exception as exc:  # noqa: BLE001
                raise PageUnavailable(
                    "数据查询页的脚本没就绪（pajax/api 未定义），可能被瑞数挡在挑战页"
                ) from exc
            if wait_ms:
                await page.wait_for_timeout(wait_ms)

            for attempt in range(attempts):
                result = await page.evaluate(
                    _QUERY_JS,
                    {"itemId": item_id, "keyword": keyword, "pageNum": page_num,
                     "pageSize": page_size},
                )
                body = (result or {}).get("body")
                # 瑞数偶尔让首枪落到 null（页面刚建立文档时 cookie 还没铺开）：
                # 重新走一次 home 让挑战重算，比原地重试有效（实测原地重试仍是 null）。
                if isinstance(body, dict) and body.get("code") is not None:
                    return body
                last_error = (result or {}).get("error") or "查询返回空信封"
                if attempt + 1 < attempts:
                    await page.reload(wait_until="domcontentloaded", timeout=45_000)
                    try:
                        # 页面常驻一个在线客服 websocket，"networkidle" 不一定到得了，
                        # 所以给短超时，等不到就继续（等不到不等于失败）
                        await page.wait_for_load_state("networkidle", timeout=8_000)
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        await page.wait_for_function(_READY_JS, timeout=ready_timeout_ms)
                    except Exception:  # noqa: BLE001
                        pass
                    await page.wait_for_timeout(4000)
            return {"code": None, "data": None, "message": last_error}
        finally:
            await browser.close()
