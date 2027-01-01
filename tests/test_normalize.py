"""输入归一化的契约测试。

这些断言直接对应 docs/research/sources-recon.md §C 里记录的坑：
编号三套文法、名称不能做主键、全角括号。
"""

from __future__ import annotations

import pytest

from qualiquery.core.normalize import (
    TargetKind,
    apex_domain,
    name_hash,
    normalize_license_no,
    normalize_name,
    parse_target,
    split_domain,
)


@pytest.mark.parametrize(
    ("raw", "expected_kind", "expected_norm"),
    [
        ("baidu.com", TargetKind.DOMAIN, "baidu.com"),
        ("https://www.qq.com/", TargetKind.DOMAIN, "qq.com"),
        ("91440300708461136T", TargetKind.USCC, "91440300708461136T"),
        ("京ICP证030173号", TargetKind.LICENSE_NO, "京ICP证030173"),
        ("粤网文〔2024〕3363-236号", TargetKind.LICENSE_NO, "粤网文[2024]3363-236"),
        ("深圳市腾讯计算机系统有限公司", TargetKind.ENTITY_NAME, "深圳市腾讯计算机系统有限公司"),
    ],
)
def test_parse_target(raw: str, expected_kind: TargetKind, expected_norm: str) -> None:
    target = parse_target(raw)
    assert target.kind is expected_kind
    assert target.normalized == expected_norm


def test_parse_target_explicit_kind_wins() -> None:
    """显式类型优先——用户可以把一个看起来像域名的字符串当企业名搜。"""
    target = parse_target("baidu.com", TargetKind.ENTITY_NAME)
    assert target.kind is TargetKind.ENTITY_NAME


def test_empty_target_rejected() -> None:
    with pytest.raises(ValueError):
        parse_target("   ")


def test_name_normalize_fullwidth_brackets() -> None:
    assert normalize_name("行吟信息科技（上海）有限公司") == "行吟信息科技(上海)有限公司"
    assert normalize_name(" 深圳市腾讯  计算机系统有限公司 ") == "深圳市腾讯计算机系统有限公司"


def test_license_normalize_keeps_distinct_grammars() -> None:
    # 三套文法归一化后仍应彼此不同，否则会被误判为同一条记录
    assert normalize_license_no("B1.B2-20235799") == "B1.B2-20235799"
    assert normalize_license_no("合字 B2-20240057") == "合字B2-20240057"
    assert normalize_license_no("粤网文〔2024〕3363-236号") == "粤网文[2024]3363-236"


def test_entity_key_uses_uscc_first() -> None:
    uscc = parse_target("91440300708461136T")
    name = parse_target("深圳市腾讯计算机系统有限公司")
    assert uscc.entity_key == "91440300708461136T"
    assert name.entity_key == name_hash(name.normalized)
    assert name.entity_key.startswith("n_")


def test_entity_key_stable_across_formats() -> None:
    """全角/半角括号写法不同但指同一主体时，应聚到同一个 key。"""
    a = parse_target("行吟信息科技（上海）有限公司")
    b = parse_target("行吟信息科技(上海)有限公司")
    assert a.entity_key == b.entity_key


@pytest.mark.parametrize(
    ("raw", "apex", "host"),
    [
        ("https://www.qq.com/", "qq.com", "qq.com"),
        ("http://Sports.Sina.COM.CN/path?x=1#a", "sina.com.cn", "sports.sina.com.cn"),
        ("v.qq.com", "qq.com", "v.qq.com"),
        ("example.com.cn:8080/", "example.com.cn", "example.com.cn"),
        ("www1.baidu.com.", "baidu.com", "baidu.com"),
        ("m.baidu.com", "baidu.com", "baidu.com"),
        ("1.2.3.4:8080", "1.2.3.4", "1.2.3.4"),
        ("blog.example.co.uk", "example.co.uk", "blog.example.co.uk"),
        ("http://user:pw@a.b.example.org:8080/x", "example.org", "a.b.example.org"),
        ("baidu.com。", "baidu.com", "baidu.com"),
    ],
)
def test_domain_strips_scheme_subdomain_and_tail(raw: str, apex: str, host: str) -> None:
    """用户粘进来的可能是整条 URL，也可能是子域；统一剥到主域。"""
    target = parse_target(raw)
    assert target.kind is TargetKind.DOMAIN
    assert target.normalized == apex
    assert target.host == host


def test_subdomain_and_apex_share_entity_key() -> None:
    """子域与主域必须聚合到同一个主体，否则同一家公司的备案会分裂成多条记录。"""
    assert parse_target("v.qq.com").entity_key == parse_target("qq.com").entity_key
    assert parse_target("https://www.qq.com/").entity_key == parse_target("qq.com").entity_key


def test_apex_domain_keeps_multi_part_suffix() -> None:
    assert apex_domain("sports.sina.com.cn") == "sina.com.cn"
    assert apex_domain("a.b.example.co.uk") == "example.co.uk"
    assert apex_domain("qq.com") == "qq.com"
    assert apex_domain("192.168.1.1") == "192.168.1.1"


def test_split_domain_rejects_non_hosts() -> None:
    assert split_domain("深圳市腾讯计算机系统有限公司") is None
    assert split_domain("randomword") is None
    assert split_domain("") is None


@pytest.mark.parametrize("name", ["青岚数字科技有限公司", "海川设备集团", "东方证券", "第七号工作室", "123号数字科技有限公司"])
def test_company_names_do_not_look_like_licences(name):
    assert parse_target(name).kind == TargetKind.ENTITY_NAME


@pytest.mark.parametrize("number", ["合字 B2-20240057", "B1.B2-20235799", "粤B2-20000001", "京公网安备11000002000001号", "网信算备110000001234501号"])
def test_licence_markers_need_a_number(number):
    assert parse_target(number).kind == TargetKind.LICENSE_NO


def test_domain_with_number_stays_domain():
    assert parse_target("https://icp123456.example/京ICP证030173号").kind == TargetKind.DOMAIN
