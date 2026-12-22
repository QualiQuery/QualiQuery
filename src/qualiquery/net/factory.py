"""传输层工厂：把「代理优先级 / IPv6 出口」收在一处。

作业通道与速查通道都必须从这里拿 Transport，否则两条通道对出口 IP 的处理会分叉
（参考项目正是栽在这类分叉上：池子与查询内核各管一段，互不相干）。
"""

from __future__ import annotations

import logging

from qualiquery.core.config import config
from qualiquery.core.proxy_pool import pick_proxy
from qualiquery.net.ipv6_pool import ipv6_pool
from qualiquery.net.transport import Transport

log = logging.getLogger("qualiquery.transport")


async def make_transport(*, proxy: str | None = None) -> Transport:
    """按优先级决定出口：显式代理 > 隧道 > 代理池 > IPv6 池 > 直连。"""
    if proxy is None:
        proxy = await pick_proxy()
    interface: str | None = None
    if proxy is None and config.proxy.local_ipv6_pool.enable:
        interface = ipv6_pool.next_address()
        if interface:
            log.debug("使用 IPv6 出口 %s", interface)
    return Transport(proxy=proxy, interface=interface)
