"""HTTP 传输层（L1）。

实测结论（docs/DESIGN.md §5.1）：第一道关不是验证码，是 IP/UA 信誉与 TLS/JS 挑战。
所以这里做三件事：

1. 用 ``curl_cffi`` 伪装 Chrome 指纹（``impersonate="chrome"``），这是能不能拿到
   正常响应的前提——裸 httpx 对 ``gsxt`` / ``beian.miit.gov.cn`` 直接 403/521；
2. 按 host 限速（``core.ratelimit``），一个慢站不拖死整批；
3. **把失败分类成结构化语义**（blocked / unavailable / parse_error），
   前端才能给出可操作提示，而不是一句"查询失败"。

L2（Cookie 桥）与 L3（人工兜底）需要 Playwright，属 optional extra，见 ``browser.py``（P2）。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import ujson
from curl_cffi import requests as curl_requests

from qualiquery.core.config import config
from qualiquery.core.ratelimit import limiter

log = logging.getLogger("qualiquery.transport")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# 已知的 WAF 指纹（实测命中，见 sources-recon.md）
_BLOCK_MARKERS = (
    "当前访问疑似黑客攻击",
    "创宇盾",
    "yunaq.com",
    "访问被拦截",
    "请开启JavaScript",
)


class TransportError(Exception):
    """所有传输失败的基类。``kind`` 会直接进 SSE 的 ``reason`` 字段。"""

    kind = "error"

    def __init__(self, message: str, *, detail: str | None = None, extra: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail
        # 需要回传给前端的附加信息（例如人工验证码的 ticket 与图片）
        self.extra = extra or {}

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": self.kind, "message": self.message, "detail": self.detail}
        if self.extra:
            payload["extra"] = self.extra
        return payload


class SourceBlocked(TransportError):
    """源站在验证码之前就把我们拦了：WAF、IP 信誉、频控。"""

    kind = "blocked"


class SourceUnavailable(TransportError):
    """源站可达但暂时不可用：超时、5xx、连接失败。"""

    kind = "unavailable"


class ParseError(TransportError):
    """响应拿到了但结构不认识——极可能是站点改版（风险 R1）。"""

    kind = "parse_error"


@dataclass(slots=True)
class HttpResult:
    status: int
    url: str
    text: str
    content: bytes
    headers: dict[str, str] = field(default_factory=dict)
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def json(self) -> Any:
        try:
            return ujson.loads(self.text)
        except Exception as exc:  # noqa: BLE001
            raise ParseError(f"响应不是合法 JSON: {exc}", detail=self.text[:200]) from exc


class Transport:
    """一次查询生命周期内复用一个会话（cookie 在会话里自动累积）。"""

    def __init__(
        self,
        *,
        impersonate: str = "chrome",
        timeout: int | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        interface: str | None = None,
        cookies: dict[str, str] | None = None,
    ) -> None:
        self._impersonate = impersonate
        self._timeout = timeout or config.system.http_client_timeout
        self._proxy = proxy
        # IPv6 出口：curl_cffi 没有 local_addr，只能走 interface（CURLOPT_INTERFACE）
        self._interface = interface
        self._cookies = dict(cookies or {})
        self._session: curl_requests.AsyncSession | None = None
        self._headers = {"User-Agent": DEFAULT_UA, "Accept-Language": "zh-CN,zh;q=0.9"}
        if headers:
            self._headers.update(headers)

    async def _sess(self) -> curl_requests.AsyncSession:
        if self._session is None:
            self._session = curl_requests.AsyncSession(
                impersonate=self._impersonate,
                timeout=self._timeout,
                headers=self._headers,
                proxy=self._proxy,
            )
            # 来自「Cookie 桥」的凭据：WAF 挑战算出来的 cookie 注回纯 HTTP 客户端
            for name, value in self._cookies.items():
                try:
                    self._session.cookies.set(name, value)
                except Exception:  # noqa: BLE001
                    log.debug("注入 cookie 失败：%s", name)
        return self._session

    async def aclose(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        data: Any = None,
        content: str | bytes | None = None,
        json_body: Any = None,
        timeout: int | None = None,
    ) -> HttpResult:
        host = urlsplit(url).netloc
        session = await self._sess()
        started = time.perf_counter()
        try:
            async with limiter.lease(host):
                resp = await session.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    data=data,
                    content=content,
                    json=json_body,
                    timeout=timeout or self._timeout,
                    interface=self._interface,
                )
        except TimeoutError as exc:
            raise SourceUnavailable(f"请求超时（{host}）") from exc
        except TransportError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise SourceUnavailable(f"请求失败（{host}）: {exc}") from exc

        elapsed = int((time.perf_counter() - started) * 1000)
        result = HttpResult(
            status=resp.status_code,
            url=str(resp.url),
            text=resp.text,
            content=resp.content,
            headers={k.lower(): v for k, v in dict(resp.headers).items()},
            elapsed_ms=elapsed,
        )
        self._classify(result)
        return result

    @staticmethod
    def _classify(result: HttpResult) -> None:
        if result.ok:
            return
        body_head = result.text[:800]
        if result.status == 429:
            raise SourceBlocked("请求过于频繁（429）", detail=body_head)
        if result.status in (521, 523):
            raise SourceBlocked(f"WAF/JS 挑战（{result.status}）", detail=body_head[:200])
        if result.status == 412:
            raise SourceBlocked("动态防护（412），需要浏览器过挑战", detail=body_head[:200])
        if result.status in (401, 403):
            marker = next((m for m in _BLOCK_MARKERS if m in body_head), None)
            raise SourceBlocked(
                f"访问被拒绝（{result.status}）" + (f"：{marker}" if marker else ""),
                detail=body_head[:200],
            )
        if result.status >= 500:
            raise SourceUnavailable(f"源站异常（{result.status}）", detail=body_head[:200])

    async def get(self, url: str, **kwargs: Any) -> HttpResult:
        return await self.request("GET", url, **kwargs)

    async def post_form(self, url: str, form: dict[str, Any], **kwargs: Any) -> HttpResult:
        return await self.request("POST", url, data=form, **kwargs)

    async def post_json(self, url: str, body: Any, *, ensure_ascii: bool = False, **kwargs: Any) -> HttpResult:
        text = ujson.dumps(body, ensure_ascii=ensure_ascii)
        headers = dict(kwargs.pop("headers", {}) or {})
        headers.setdefault("Content-Type", "application/json")
        return await self.request("POST", url, content=text, headers=headers, **kwargs)
