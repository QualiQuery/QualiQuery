"""纯 Python AES-ECB 的测试（FIPS-197 向量 + AJ-Captcha 实际用例）。"""

from __future__ import annotations

import base64
import json

import pytest

from qualiquery.captcha.aes_ecb import aes_ecb_encrypt
from qualiquery.captcha.aj_captcha import aes_encrypt


def test_fips197_aes128_vector():
    key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    plain = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
    assert aes_ecb_encrypt(plain, key)[:16].hex() == "3925841d02dc09fbdc118597196a0b32"


def test_fips197_aes256_vector():
    key = bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")
    plain = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")
    assert aes_ecb_encrypt(plain, key)[:16].hex() == "f3eed1bdb5d2a03c064b5a7e3db181f8"


def test_pkcs7_padding_length():
    key = b"0123456789abcdef"
    # 15 字节 → 补 1 字节；16 字节 → 补满一个整块
    assert len(aes_ecb_encrypt(b"x" * 15, key)) == 16
    assert len(aes_ecb_encrypt(b"x" * 16, key)) == 32


def test_bad_key_length():
    with pytest.raises(ValueError):
        aes_ecb_encrypt(b"data", b"short")


def test_aj_encrypt_matches_known_algorithm():
    """AJ-Captcha：AES-ECB-PKCS7(JSON, secretKey) → base64。"""
    secret = "1234567890abcdef"
    point = json.dumps({"x": 87, "y": 5}, separators=(",", ":"))
    out = aes_encrypt(point, secret)
    raw = base64.b64decode(out)
    assert len(raw) % 16 == 0
    # 同一输入必须稳定（ECB 无 IV）
    assert aes_encrypt(point, secret) == out
    # 与底层实现一致
    assert raw == aes_ecb_encrypt(point.encode(), secret.encode())


def test_aj_encrypt_rejects_bad_secret():
    with pytest.raises(ValueError):
        aes_encrypt("{}", "short")
