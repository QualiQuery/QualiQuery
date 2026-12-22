"""工信部 ICP 备案接口的协议层。

只负责"怎么跟这个接口说话"，不负责"记录长什么样"（那是适配器的事）。
所有端点均已在本机实测（见 docs/research/icp-query-feature-spec.md 与 P0 验证记录）。
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from typing import Any

from qualiquery.captcha.base import CaptchaKind, Challenge, Solution
from qualiquery.captcha.slider import SliderGapSolver  # noqa: F401 — 导入即注册求解器
from qualiquery.net.transport import ParseError, SourceBlocked, SourceUnavailable, Transport

API = "https://hlwicpfwc.miit.gov.cn/icpproject_query/api"

# 查询类型 → (serviceType, 是否黑名单)
TYPE_MAP: dict[str, tuple[int, bool]] = {
    "web": (1, False),
    "app": (6, False),
    "mapp": (7, False),
    "kapp": (8, False),
    "bweb": (0, True),
    "bapp": (6, True),
    "bmapp": (7, True),
    "bkapp": (8, True),
}

BASE_HEADERS = {
    "Origin": "https://beian.miit.gov.cn",
    "Referer": "https://beian.miit.gov.cn/",
    "Accept": "application/json, text/plain, */*",
}

# token 是 IP 无关的，进程内复用即可：一次速查因此少打一个 auth 请求
_TOKEN: dict[str, str | int] = {"value": "", "expires_ms": 0}
_TOKEN_LOCK = asyncio.Lock()


def _client_uid() -> str:
    """接口要求一个 UUID-ish 的 clientUid，值本身不校验，只要形如 UUID。"""
    return "point-00000000-0000-4000-8000-000000000000"


class MiitIcpClient:
    """一次查询生命周期内的接口会话（token 复用、cookie 复用）。"""

    def __init__(self, transport: Transport) -> None:
        self._t = transport
        self.token: str = ""
        self.token_expire_ms: int = 0

    # ---- 1) 取 token ----
    async def auth(self) -> str:
        now_ms = int(time.time() * 1000)
        if self.token and self.token_expire_ms > now_ms:
            return self.token
        if _TOKEN["value"] and int(_TOKEN["expires_ms"]) > now_ms:
            self.token = str(_TOKEN["value"])
            self.token_expire_ms = int(_TOKEN["expires_ms"])
            return self.token
        async with _TOKEN_LOCK:
            if _TOKEN["value"] and int(_TOKEN["expires_ms"]) > now_ms:
                self.token = str(_TOKEN["value"])
                self.token_expire_ms = int(_TOKEN["expires_ms"])
                return self.token
            ts = round(time.time() * 1000)
            auth_key = hashlib.md5(("testtest" + str(ts)).encode()).hexdigest()
            resp = await self._t.post_form(
                f"{API}/auth",
                {"authKey": auth_key, "timeStamp": ts},
                headers=BASE_HEADERS,
            )
            data = resp.json()
            if not data.get("success"):
                raise SourceUnavailable(f"取 token 失败: {data.get('msg') or data.get('code')}")
            params = data.get("params") or {}
            self.token = params["bussiness"]
            self.token_expire_ms = int(time.time() * 1000) + int(params.get("expire") or 300_000)
            _TOKEN["value"] = self.token
            _TOKEN["expires_ms"] = self.token_expire_ms
        return self.token

    # ---- 2) 取校验图 ----
    async def get_challenge(self) -> dict[str, Any]:
        token = await self.auth()
        headers = {**BASE_HEADERS, "token": token, "Content-Type": "application/json"}
        resp = await self._t.post_json(
            f"{API}/image/getCheckImagePoint",
            {"clientUid": _client_uid()},
            headers=headers,
        )
        data = resp.json()
        params = data.get("params") or {}
        if not params.get("bigImage") or not params.get("smallImage"):
            raise SourceUnavailable(f"取校验图失败: {data.get('msg') or data.get('code')}")
        return params

    # ---- 3) 校验，换 sign ----
    async def verify(self, uuid: str, value: str) -> str:
        token = await self.auth()
        headers = {**BASE_HEADERS, "token": token, "Content-Type": "application/json"}
        resp = await self._t.post_json(f"{API}/image/checkImage", {"key": uuid, "value": value}, headers=headers)
        data = resp.json()
        if not data.get("success"):
            raise SourceBlocked(f"校验未通过: {data.get('msg') or data.get('code')}")
        sign = data.get("params")
        if not isinstance(sign, str) or not sign:
            raise ParseError("checkImage 未返回 sign")
        return sign

    # ---- 4) 查询 ----
    async def query(self, uuid: str, sign: str, payload: dict[str, Any]) -> dict[str, Any]:
        token = await self.auth()
        headers = {**BASE_HEADERS, "token": token, "uuid": uuid, "sign": sign}
        resp = await self._t.post_json(f"{API}/icpAbbreviateInfo/queryByCondition/", payload, headers=headers)
        return resp.json()

    async def query_black(self, uuid: str, sign: str, payload: dict[str, Any], *, is_web: bool) -> dict[str, Any]:
        token = await self.auth()
        headers = {**BASE_HEADERS, "token": token, "uuid": uuid, "sign": sign}
        endpoint = "blackListDomain/queryByCondition/" if is_web else "blackListDomain/queryByCondition_appAndMini/"
        resp = await self._t.post_json(f"{API}/{endpoint}", payload, headers=headers)
        return resp.json()

    # ---- 5) APP / 小程序 / 快应用 详情补全 ----
    async def detail(self, data_id: str, service_type: int, uuid: str, sign: str) -> dict[str, Any]:
        token = await self.auth()
        headers = {**BASE_HEADERS, "token": token, "uuid": uuid, "sign": sign}
        resp = await self._t.post_json(
            f"{API}/icpAbbreviateInfo/queryDetailByAppAndMiniId",
            {"dataId": data_id, "serviceType": service_type},
            headers=headers,
        )
        return resp.json()


def build_challenge(params: dict[str, Any]) -> Challenge:
    return Challenge(
        kind=CaptchaKind.SLIDER_GAP,
        payload={"smallImage": params.get("smallImage"), "bigImage": params.get("bigImage")},
    )


def solution_value(solution: Solution) -> str:
    return str(solution.value)
