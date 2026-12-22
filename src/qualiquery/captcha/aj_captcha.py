"""AJ-Captcha（anji-plus）验证码客户端。

流程（前端产物 `app.b7424f42.js` 里逐字确认过）：

    POST {prefix}/captcha/get    {captchaType:"blockPuzzle"}   → token / secretKey / 两张图
    POST {prefix}/captcha/check  {captchaType, pointJson, token}
    pointJson = AES-ECB-PKCS7( JSON.stringify({x, y}), key=secretKey ) 再 base64

成功返回里带 `captchaVerification`，后续业务接口把它塞进请求体。
它没有行为模型，只有位移校验——所以是图像题，不是行为题。
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field
from typing import Any

from qualiquery.captcha.base import CaptchaKind, Challenge
from qualiquery.net.transport import SourceBlocked, Transport

log = logging.getLogger("qualiquery.captcha.aj")

# AJ-Captcha 的拼图校验里 y 是常量 5（前端写死），只有 x 是解出来的
FIXED_Y = 5


def aes_encrypt(plain: str, secret: str) -> str:
    """复刻 aj-captcha 前端的 AES：**AES/ECB/PKCS7**，key 是 secretKey 的 UTF-8。

    注意是 ECB 不是 CBC —— 这一点是从前端产物里逐字确认真出来的：
    ``AES.encrypt(a, i, {mode: mode.ECB, padding: pad.Pkcs7})``，没有 iv。
    按"常见的 CBC"去猜，服务端会回 ``Given final block not properly padded``。
    """
    # 用项目内的纯 Python 实现（captcha/aes_ecb.py），不依赖 cryptography：
    # 后者会让 Windows 安装包多 3.6MB，且此前从未被声明为依赖，
    # 导致「源码安装的公安备案直接 ModuleNotFoundError」。
    from qualiquery.captcha.aes_ecb import aes_ecb_encrypt

    key = secret.encode("utf-8")
    if len(key) not in (16, 24, 32):
        raise ValueError(f"secretKey 长度异常：{len(key)}")
    return base64.b64encode(aes_ecb_encrypt(plain.encode("utf-8"), key)).decode("ascii")


@dataclass
class AjCaptcha:
    transport: Transport
    prefix: str = ""
    captcha_type: str = "blockPuzzle"
    headers: dict[str, str] = field(default_factory=dict)
    solver_kind: CaptchaKind = CaptchaKind.AJ_PUZZLE

    async def get(self) -> dict[str, Any]:
        resp = await self.transport.post_json(
            f"{self.prefix}/captcha/get",
            {"captchaType": self.captcha_type},
            headers=self.headers,
        )
        data = resp.json()
        if str(data.get("repCode")) != "0000":
            raise SourceBlocked(f"取图失败：{data.get('repCode')} {data.get('repMsg')}")
        payload = data.get("repData") or {}
        if not payload.get("token"):
            raise SourceBlocked("取图响应缺少 token")
        return payload

    async def check(self, payload: dict[str, Any], offset: int, y: int = FIXED_Y) -> str:
        secret = str(payload.get("secretKey") or "")
        point = json.dumps({"x": int(offset), "y": int(y)}, separators=(",", ":"))
        body = {
            "captchaType": self.captcha_type,
            "pointJson": aes_encrypt(point, secret),
            "token": payload.get("token"),
        }
        resp = await self.transport.post_json(f"{self.prefix}/captcha/check", body, headers=self.headers)
        data = resp.json()
        if str(data.get("repCode")) != "0000":
            raise SourceBlocked(f"校验未通过：{data.get('repCode')} {data.get('repMsg')}")
        rep = data.get("repData") or {}
        verification = rep.get("captchaVerification") if isinstance(rep, dict) else None
        if verification:
            return str(verification)
        # 这个部署不回传 captchaVerification，而是由前端**自己算**：
        #   captchaVerification = AES-ECB-PKCS7( token + "---" + JSON.stringify({x,y}), secretKey )
        # 见 app.b7424f42.js: `w(this.backToken+"---"+JSON.stringify({x:t,y:5}), this.secretKey)`
        token = str(payload.get("token") or "")
        if not token:
            raise SourceBlocked("校验响应缺少 captchaVerification，且本地无法重建（无 token）")
        return aes_encrypt(f"{token}---{point}", secret)

    async def solve_once(self, *, retries: int = 3) -> str:
        """取图 → 求解 → 校验，返回 captchaVerification。失败自动换一张重试。"""
        from qualiquery.captcha.base import get_solver

        solver = get_solver(self.solver_kind)
        if solver is None:
            raise SourceBlocked(f"求解器未注册：{self.solver_kind}")

        last_reason = "未知"
        for attempt in range(1, max(1, retries) + 1):
            payload = await self.get()
            challenge = Challenge(
                kind=self.solver_kind,
                payload={
                    "originalImageBase64": payload.get("originalImageBase64"),
                    "jigsawImageBase64": payload.get("jigsawImageBase64"),
                    "wordList": payload.get("wordList"),
                },
            )
            solution = solver.solve(challenge)
            if solution is None:
                last_reason = "拼图定位失败"
                log.info("AJ-Captcha 第 %s 次定位失败，换图重试", attempt)
                continue
            try:
                return await self.check(payload, int(solution.value))
            except SourceBlocked as exc:
                last_reason = exc.message
                log.info("AJ-Captcha 第 %s 次校验失败：%s", attempt, exc.message)
                continue
        raise SourceBlocked(f"连续 {retries} 次未通过验证码：{last_reason}")
