"""适配器契约。

两条铁律（docs/DESIGN.md §3.2）：

1. 适配器不造 HTTP 客户端、不写文件、不打 stdout 日志，全部从 ``ctx`` 拿；
2. 适配器不猜。没有的字段就留 ``None``，匹配不到主体就抛 ``SourceUnavailable``，
   不要用字符串相似度硬凑一条记录出来。
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar

from qualiquery.captcha.base import CaptchaKind
from qualiquery.core.normalize import Target, TargetKind, normalize_license_no
from qualiquery.net.transport import Transport


class Capability(StrEnum):
    HTTP = "http"                # 纯 HTTP 可完成
    BROWSER = "browser"          # 需要真实浏览器（JS 挑战 / 行为验证）
    MANUAL_ONCE = "manual_once"  # 首次需人工过码，之后会话复用


class Channel(StrEnum):
    INDEX = "index"    # 批次名单 / 可枚举接口，落本地索引
    LOOKUP = "lookup"  # 单条实时查询


class LicenseStatus(StrEnum):
    VALID = "valid"
    EXPIRED = "expired"
    REVOKED = "revoked"
    UNKNOWN = "unknown"
    NOT_LISTED = "not_listed"


@dataclass(slots=True)
class LicenseDraft:
    """适配器产出的一条资质记录（落库前形态）。"""

    category: str
    license_no_raw: str = ""
    scope: str | None = None
    # 默认不是 VALID：早先默认 VALID 让「没算过状态」的适配器（ICP、药监）
    # 把每条记录都渲染成「有效」，而它们既无有效期也无源站状态可依据。
    # 现在默认 None：序列化时按 expires_at 推导，没有依据就落 UNKNOWN，
    # 并用 status_basis 说明这个状态是怎么来的。
    status: str | None = None
    issued_at: str | None = None
    expires_at: str | None = None
    authority: str | None = None
    confidence: float = 0.9
    payload: Any = None
    cached: bool = False
    # source：适配器按源站字段算过；expiry：按 expires_at 与今天比；hit：只是命中，没有依据
    status_basis: str = "hit"

    def __post_init__(self) -> None:
        # 只要适配器显式给了状态，就认为它算过（basis=source）；没给就是 hit。
        if self.status is not None and self.status_basis == "hit":
            self.status_basis = "source"

    @property
    def license_no_normalized(self) -> str:
        return normalize_license_no(self.license_no_raw)


@dataclass(frozen=True, slots=True)
class SourceDescriptor:
    id: str
    label: str
    categories: tuple[str, ...]
    channel: Channel
    target_kinds: tuple[TargetKind, ...]
    requires: frozenset[Capability]
    captcha: CaptchaKind
    ttl_days: int
    caveats: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "categories": list(self.categories),
            "channel": str(self.channel),
            "target_kinds": [str(k) for k in self.target_kinds],
            "requires": [str(c) for c in sorted(self.requires)],
            "captcha": str(self.captcha),
            "ttl_days": self.ttl_days,
            "caveats": list(self.caveats),
        }


@dataclass(slots=True)
class LookupContext:
    """适配器能用到的一切能力，都由编排层注入。"""

    target: Target
    transport: Transport
    params: dict[str, Any] = field(default_factory=dict)
    job_id: str | None = None
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("qualiquery.adapter"))

    @property
    def entity_key(self) -> str:
        return self.target.entity_key

    @property
    def value(self) -> str:
        """用户原样输入（仅用于日志与展示）。"""
        return self.target.value

    @property
    def query_value(self) -> str:
        """发给源站的检索词：**必须是归一化值**，不是原样输入。

        这里踩过一次真实的坑：把 ``https://www.qq.com/`` 原样发给工信部接口，
        上游会当成一个叫这个名字的网站去查，结果必然是 0 条。
        用户看到的就是"官方数据源查不到"——但错在我们。
        """
        return self.target.normalized or self.target.value

    def log(self, msg: str, *args: Any) -> None:
        self.logger.info(msg, *args)


class Adapter(ABC):
    """所有源适配器的基类。子类只需声明元数据，并实现 ``lookup``（或 ``refresh``）。"""

    id: ClassVar[str]
    label: ClassVar[str]
    categories: ClassVar[tuple[str, ...]] = ()
    channel: ClassVar[Channel] = Channel.LOOKUP
    target_kinds: ClassVar[tuple[TargetKind, ...]] = (TargetKind.ENTITY_NAME,)
    requires: ClassVar[frozenset[Capability]] = frozenset({Capability.HTTP})
    captcha_kind: ClassVar[CaptchaKind] = CaptchaKind.NONE
    ttl_days: ClassVar[int] = 30
    caveats: ClassVar[tuple[str, ...]] = ()
    version: ClassVar[str] = "1"
    # 需要人工时的补充说明（例如「信用代码可全自动，证号需人工」）
    auto_note: ClassVar[str | None] = None

    @classmethod
    def descriptor(cls) -> SourceDescriptor:
        return SourceDescriptor(
            id=cls.id,
            label=cls.label,
            categories=cls.categories,
            channel=cls.channel,
            target_kinds=cls.target_kinds,
            requires=cls.requires,
            captcha=cls.captcha_kind,
            ttl_days=cls.ttl_days,
            caveats=cls.caveats,
        )

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        """缓存键要对齐：作业通道与速查通道必须算出同一个 key。

        子类把「不传也会生效」的默认参数放这里（如 ICP 的 ``icp_type`` /
        分页默认值），否则两条通道各写一份缓存，永远互相 miss。
        """
        return {}

    @abstractmethod
    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        """单条查询。没有记录返回空列表；查不到抛 ``SourceUnavailable``。"""
        raise NotImplementedError

    async def refresh(self, cursor: str | None, ctx: LookupContext) -> AsyncIterator[LicenseDraft]:
        """全量/增量拉取（仅 INDEX 通道需要）。"""
        raise NotImplementedError(f"{self.id} 未实现索引通道")
        yield LicenseDraft(category="")  # pragma: no cover
