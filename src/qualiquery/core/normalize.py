"""输入归一化与编号归一化。

设计约束（见 docs/DESIGN.md §2、docs/research/sources-recon.md §C）：
- 主体**不能**靠名称做等值匹配，统一社会信用代码才是主键；
- 证照编号至少有三套文法，必须保留原文（raw），归一化只用于比对与展示。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum


class TargetKind(StrEnum):
    DOMAIN = "domain"
    ENTITY_NAME = "entity_name"
    USCC = "uscc"
    LICENSE_NO = "license_no"
    APP_NAME = "app_name"


@dataclass(frozen=True, slots=True)
class Target:
    kind: TargetKind
    value: str
    normalized: str
    # 域名被剥到主域之前的完整主机名（不含协议/端口/路径）。
    # 用于「主域名查不到时退回原始子域」这类降级，见 ICP 适配器。
    host: str | None = None

    @property
    def entity_key(self) -> str:
        """主体聚合键：USCC 优先，退化到名称哈希。

        注意：名称哈希只保证「同一个写法聚合到一起」，不保证「同一家企业聚合到一起」。
        这是有意的取舍——宁可在界面上显示两个主体，也不要把两家公司合并。
        """
        if self.kind is TargetKind.USCC:
            return self.normalized.upper()
        return name_hash(self.normalized)


# 用户粘进来的东西长什么样都有可能：带协议、带 userinfo、带端口、带路径、
# 带查询串、结尾多一个斜杠、中文句号、首尾引号。先全部剥掉，再看剩下的是不是主机名。
_URL_LIKE_RE = re.compile(
    r"^(?:[a-z][a-z0-9+.\-]*://)?(?:[^@/\s]*@)?(\[[0-9a-f:]+\]|[^/?#:\s]+)(?::\d{1,5})?(?:[/?#].*)?$",
    re.I,
)
# 主机名：必须至少含一个点（排除 localhost / 内网单词），允许 IPv6 方括号形式
_HOST_OK_RE = re.compile(
    r"^(?:\[[0-9a-f:]+\]|[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)+)$",
    re.I,
)
# 二级公共后缀：不内置全量 PSL，只覆盖中文场景 + 常见多段后缀。
# 漏掉的后果是「剥多了一层」（如把 example.co.xx 切成 co.xx），比剥不动更糟，
# 所以这里宁可保守：不在表里的多段后缀一律按 eTLD+1 的普通规则处理。
_MULTI_SUFFIX = frozenset(
    {
        "com.cn", "net.cn", "org.cn", "gov.cn", "edu.cn", "ac.cn", "mil.cn",
        "com.hk", "net.hk", "org.hk", "edu.hk", "gov.hk",
        "com.tw", "net.tw", "org.tw", "edu.tw", "gov.tw",
        "co.uk", "org.uk", "ac.uk", "gov.uk",
        "co.jp", "ne.jp", "or.jp", "ac.jp", "go.jp",
        "com.au", "net.au", "org.au", "co.nz",
        "com.sg", "com.my", "co.kr", "or.kr",
        "com.br", "com.mx", "co.in", "co.za", "com.ru",
    }
)
# 常见「不算主体」的前缀，直接剥掉（www1 / www2 这类分站也要一起剥）
_STRIP_PREFIX_RE = re.compile(r"^(?:www\d*|m|wap|mobile)$", re.I)
_USCC_RE = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{2}[0-9]{6}[0-9A-HJ-NPQRTUWXY]{10}$")
# 「数字」「设备」「证券」常见于企业名称。只在编号结构中识别字、备、证等标记。
_LICENSE_HINT_RE = re.compile(
    r"(?:ICP[备证]?|网文|网信算备|字|证|备|第|公网安备)[\[(A-Z\d\-]*\d{3,}"
    r"|(?:[AB]\d\.)*[AB]\d-\d{6,}|[A-Z]{2,4}-?[A-Z]?\d{6,14}"
    r"|\d{3,}号(?:-\d+)?$",
    re.I,
)


def _strip_to_host(raw: str) -> str | None:
    """把一段输入剥成裸主机名；剥不出来返回 None。

    处理：协议头、userinfo、端口、路径/查询/锚点、尾部点、首尾引号、
    中文句号、全角空格、``www`` / ``m`` / ``wap`` / ``mobile`` 前缀。
    """
    text = (raw or "").strip().strip("\"'<>").replace("。", ".").replace("．", ".")
    text = re.sub(r"\s+", "", text)
    if not text:
        return None
    match = _URL_LIKE_RE.match(text)
    if match is None:
        return None
    host = match.group(1).lower().rstrip(".")
    if host.startswith("["):
        return host
    labels = host.split(".")
    while len(labels) > 2 and _STRIP_PREFIX_RE.match(labels[0]):
        labels = labels[1:]
    host = ".".join(labels)
    return host if _HOST_OK_RE.match(host) else None


def apex_domain(host: str) -> str:
    """剥到可注册主域（eTLD+1）。子域一律归到主域，因为备案是按主体主域登记的。"""
    if host.startswith("["):
        return host
    labels = host.split(".")
    if len(labels) <= 2 or all(label.isdigit() for label in labels):
        return host  # 已经是主域，或 IPv4 地址
    if ".".join(labels[-2:]) in _MULTI_SUFFIX:
        return ".".join(labels[-3:]) if len(labels) >= 3 else host
    return ".".join(labels[-2:])


def split_domain(raw: str) -> tuple[str, str] | None:
    """返回 (完整主机名, 主域)；不是域名形态则返回 None。"""
    host = _strip_to_host(raw)
    if host is None:
        return None
    return host, apex_domain(host)


def name_hash(name: str) -> str:
    """名称的稳定短哈希，作为 entity_key 的退化形式。"""
    return "n_" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]


def normalize_name(value: str) -> str:
    """企业名归一化：全角转半角括号、去空白、统一大小写之外不做任何猜测性改写。"""
    text = value.strip()
    text = text.replace("（", "(").replace("）", ")").replace("〔", "[").replace("〕", "]")
    text = re.sub(r"\s+", "", text)
    return text


def parse_target(value: str, kind: TargetKind | str | None = None) -> Target:
    """把用户输入归一化成一个 Target。显式 kind 优先，否则自动识别。"""
    raw = (value or "").strip()
    if not raw:
        raise ValueError("查询内容不能为空")

    if kind:
        k = TargetKind(kind)
        normalized = _normalize_by_kind(raw, k)
        host = None
        if k is TargetKind.DOMAIN:
            parts = split_domain(raw)
            host = parts[0] if parts else None
        return Target(kind=k, value=raw, normalized=normalized, host=host)

    if _USCC_RE.match(raw.upper()):
        return Target(TargetKind.USCC, raw, raw.upper())

    compact = normalize_license_no(raw)
    if re.fullmatch(r"(?:[AB]\d\.)+[AB]\d-\d{6,}", compact, re.I):
        return Target(TargetKind.LICENSE_NO, raw, compact)

    if parts := split_domain(raw):
        host, apex = parts
        return Target(TargetKind.DOMAIN, raw, apex, host=host)

    if _LICENSE_HINT_RE.search(re.sub(r"\s+", "", raw.translate(_FULLWIDTH_MAP))) and not raw.endswith(
        ("公司", "集团", "企业", "中心")
    ):
        return Target(TargetKind.LICENSE_NO, raw, compact)
    return Target(TargetKind.ENTITY_NAME, raw, normalize_name(raw))


def _normalize_by_kind(raw: str, kind: TargetKind) -> str:
    if kind is TargetKind.USCC:
        return raw.upper()
    if kind is TargetKind.DOMAIN:
        parts = split_domain(raw)
        return parts[1] if parts else raw.lower()
    if kind is TargetKind.LICENSE_NO:
        return normalize_license_no(raw)
    if kind is TargetKind.ENTITY_NAME:
        return normalize_name(raw)
    return raw.strip()


_FULLWIDTH_MAP = str.maketrans(
    {"（": "(", "）": ")", "〔": "[", "〕": "]", "［": "[", "］": "]", "－": "-", "—": "-", "–": "-"}
)


def normalize_license_no(raw: str) -> str:
    """证照编号归一化：去全角、去空白、统一破折号、去尾部「号」字。

    只为**比对与展示**服务。匹配时永远优先用 ``*_raw``，归一化值只做辅助键
    （原因见 sources-recon.md §C1：同一字段里混着中英两套命名文法）。
    """
    if not raw:
        return ""
    text = raw.translate(_FULLWIDTH_MAP)
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[—–]", "-", text)
    text = re.sub(r"-{2,}", "-", text)
    text = re.sub(r"号$", "", text)
    return text.strip()


def redact_request_digest(payload: dict) -> str:
    """请求参数摘要：用于证据留痕，但不落 cookie/代理凭证。"""
    safe = {k: v for k, v in payload.items() if k not in {"cookie", "proxy", "authorization"}}
    return hashlib.sha256(repr(sorted(safe.items())).encode("utf-8")).hexdigest()[:32]
