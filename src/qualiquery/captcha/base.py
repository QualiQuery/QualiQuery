"""求解器契约。

设计原则（DESIGN §6）：
- 求解失败返回 ``None``，**不要"自信地错"**——错误偏移比没有偏移更糟；
- 求解参数来自配置，不在算法里写死；
- 失败样本落盘，用于回归与后续训练。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable


class CaptchaKind(StrEnum):
    NONE = "none"
    SLIDER_GAP = "slider_gap"        # 纯色缺口滑块（工信部 ICP）
    AJ_PUZZLE = "aj_puzzle"          # AJ-Captcha 拼图（网信办 / 公安）
    AJ_CLICK_WORD = "aj_click_word"  # AJ-Captcha 点选文字
    IMG_CHAR = "img_char"            # 4-6 位字符码
    GEETEST = "geetest"              # 极验行为轨迹（不承诺稳定）


@dataclass(slots=True)
class Challenge:
    """一次验证码挑战。"""

    kind: CaptchaKind
    payload: dict[str, Any] = field(default_factory=dict)

    def b64(self, key: str) -> bytes:
        raw = self.payload.get(key) or ""
        if isinstance(raw, bytes):
            return raw
        return base64.b64decode(raw.split(",")[-1])


@dataclass(slots=True)
class Solution:
    """求解结果。``value`` 的具体含义由 kind 决定（偏移量 / 坐标串 / 文本）。"""

    value: str
    kind: CaptchaKind
    confidence: float = 1.0
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SolveResult:
    ok: bool
    solution: Solution | None
    reason: str | None = None
    elapsed_ms: float = 0.0


@runtime_checkable
class Solver(Protocol):
    kind: CaptchaKind
    version: str

    def solve(self, challenge: Challenge) -> Solution | None: ...


_REGISTRY: dict[CaptchaKind, Solver] = {}


def register(solver: Solver | type[Solver]) -> Solver:
    """注册求解器。传类也可以（会实例化），但不要把它当装饰器用——
    装饰器会把类名替换成实例，调用方就没法再 isinstance 了。"""
    instance = solver() if isinstance(solver, type) else solver
    _REGISTRY[instance.kind] = instance
    return instance


def get_solver(kind: CaptchaKind | str) -> Solver | None:
    return _REGISTRY.get(CaptchaKind(kind))
