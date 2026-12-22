"""代理池与 IPv6 池的纯逻辑测试（不联网）。"""

from __future__ import annotations

from qualiquery.core.proxy_pool import normalize_proxy
from qualiquery.net.ipv6_pool import Ipv6Pool, list_public_ipv6


def test_normalize_proxy_forms():
    assert normalize_proxy("1.2.3.4:8080") == "http://1.2.3.4:8080"
    assert normalize_proxy("http://1.2.3.4:8080") == "http://1.2.3.4:8080"
    assert normalize_proxy("socks5://user:pw@1.2.3.4:1080") == "socks5://user:pw@1.2.3.4:1080"
    assert normalize_proxy(" 1.2.3.4:8080 ") == "http://1.2.3.4:8080"


def test_normalize_proxy_rejects_junk():
    # 参考项目直接 f"http://{x}" 拼，遇到带 scheme 的会拼成 http://http://…
    assert normalize_proxy("") is None
    assert normalize_proxy("not-a-proxy") is None
    assert normalize_proxy("ftp://1.2.3.4:21") is None
    assert normalize_proxy("1.2.3.4") is None


def test_ipv6_pool_rotates_and_skips_blocked():
    pool = Ipv6Pool(addresses=["2001:db8::1", "2001:db8::2", "2001:db8::3"])
    seen = {pool.next_address() for _ in range(3)}
    assert seen == {"2001:db8::1", "2001:db8::2", "2001:db8::3"}

    pool.report_blocked("2001:db8::1")
    for _ in range(6):
        assert pool.next_address() != "2001:db8::1"


def test_ipv6_pool_empty_returns_none():
    assert Ipv6Pool(addresses=[]).next_address() is None


def test_list_public_ipv6_runs_without_error():
    """真实环境里可能一个都没有，但不能抛异常。"""
    addresses = list_public_ipv6()
    assert isinstance(addresses, list)
