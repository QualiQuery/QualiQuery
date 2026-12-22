"""IPv6 出口地址池。

参考项目里这块是**脱耦的死代码**：`beian` 构造时把地址表快照下来，池子后来补的地址
对出口没有任何影响（见 docs/research/icp-query-port-spec.md）。这里改成与传输层同源：
``Transport(interface=...)`` 直接把地址交给 libcurl 的 CURLOPT_INTERFACE。

两点必须说清楚，不装懂：
1. curl_cffi 没有 ``local_addr``，只有 ``interface``；
2. ``interface`` 传 IPv6 字面量的跨平台行为**未验证**（Windows/libcurl 后端差异），
   所以默认关闭，失败时自动降级为直连并记一条 warning，而不是静默失效。
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from qualiquery.core.config import config

log = logging.getLogger("qualiquery.ipv6")

BLOCK_TTL_SECONDS = 300


def _is_public_ipv6(address: str) -> bool:
    low = address.lower()
    return not (low.startswith("fe80") or low.startswith("fc00") or low.startswith("fd00"))


def _run(cmd: list[str], timeout: float = 5.0) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except Exception:  # noqa: BLE001
        return ""
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            return out.stdout.decode(encoding)
        except Exception:  # noqa: BLE001
            continue
    return out.stdout.decode("utf-8", errors="ignore")


def list_public_ipv6() -> list[str]:
    """列出本机已配置的公网 IPv6（Windows 走 netsh，Linux 走 ip -6 addr）。"""
    found: list[str] = []
    if shutil.which("netsh"):
        output = _run(["netsh", "interface", "ipv6", "show", "addresses"])
        for line in output.splitlines():
            text = line.strip()
            if not any(key in text for key in ("公用", "手动", "Public", "Manual")):
                continue
            if ":" not in text:
                continue
            parts = text.split()
            candidate = parts[-1].split("/")[0]
            if ":" in candidate and _is_public_ipv6(candidate):
                found.append(candidate)
    if shutil.which("ip"):
        output = _run(["ip", "-6", "addr", "show"])
        for line in output.splitlines():
            text = line.strip()
            if "inet6" not in text or "scope global" not in text:
                continue
            candidate = text.split()[1].split("/")[0]
            if _is_public_ipv6(candidate):
                found.append(candidate)
    return list(dict.fromkeys(found))


def add_ipv6_addresses(prefix: str, count: int, interface: str | None = None) -> list[str]:
    """从一个 /64 前缀派生并挂载 N 个地址。需要管理员权限，失败如实返回空表。"""
    added: list[str] = []
    if not prefix:
        return added
    for _ in range(max(0, count)):
        token = uuid.uuid4().hex
        address = f"{prefix}:{token[0:4]}:{token[4:8]}:{token[8:12]}:{token[12:16]}"
        if shutil.which("netsh"):
            cmd = [
                "netsh",
                "interface",
                "ipv6",
                "add",
                "address",
                interface or config.proxy.local_ipv6_pool.ipv6_network_card,
                address,
                "store=active",
                "skipassource=true",
            ]
        else:
            cmd = ["ip", "-6", "addr", "add", address, "dev", interface or config.proxy.local_ipv6_pool.ipv6_network_card]
        result = subprocess.run(cmd, capture_output=True, check=False)
        if result.returncode == 0:
            added.append(address)
        else:
            log.warning("挂载 IPv6 失败：%s（多半是权限不足）", address)
            break
    return added


@dataclass
class Ipv6Pool:
    addresses: list[str] = field(default_factory=list)
    _index: int = 0
    _blocked: dict[str, float] = field(default_factory=dict)

    def _alive(self, address: str) -> bool:
        import time

        until = self._blocked.get(address)
        if until is None:
            return True
        if time.monotonic() >= until:
            self._blocked.pop(address, None)
            return True
        return False

    def next_address(self) -> str | None:
        if not self.addresses:
            return None
        for _ in range(len(self.addresses) * 2):
            self._index = (self._index + 1) % len(self.addresses)
            candidate = self.addresses[self._index]
            if self._alive(candidate):
                return candidate
        log.warning("IPv6 池内地址全部处于拦截冷却中")
        return None

    def report_blocked(self, address: str | None) -> None:
        if not address:
            return
        import time

        self._blocked[address] = time.monotonic() + BLOCK_TTL_SECONDS
        log.info("IPv6 %s 被源站拦截，冷却 %ss", address, BLOCK_TTL_SECONDS)

    async def start(self) -> None:
        cfg = config.proxy.local_ipv6_pool
        self.addresses = list_public_ipv6()
        if cfg.enable and cfg.pool_num > 0 and cfg.ipv6_network_card:
            prefix = self._guess_prefix()
            if prefix:
                added = await asyncio.to_thread(
                    add_ipv6_addresses, prefix, cfg.pool_num, cfg.ipv6_network_card
                )
                self.addresses = list(dict.fromkeys(self.addresses + added))
        log.info("IPv6 池就绪：%s 个地址", len(self.addresses))

    def _guess_prefix(self) -> str | None:
        """从已有公网地址里推一个 /64 前缀（取前 4 段）。"""
        if not self.addresses:
            return None
        parts = self.addresses[0].split(":")
        return ":".join(parts[:4]) if len(parts) >= 4 else None


ipv6_pool = Ipv6Pool()


def data_dir() -> Path:
    from qualiquery.core.config import store

    return store.data_dir
