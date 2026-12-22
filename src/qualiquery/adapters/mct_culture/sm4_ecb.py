"""SM4-ECB，且**严格对齐 zwfw.mct.gov.cn 前端 ``sm4.js`` 的语义**（含它的非标准处）。

为什么要这么写（这是实测踩出来的，不是猜的）：

- 标准 SM4 的 L 变换是 ``b ^ ROTL(b,2) ^ ROTL(b,10) ^ ROTL(b,18) ^ ROTL(b,24)``，
  其中 ROTL 是**逻辑**左循环移位。
- 该站点的 ``sm4.js`` 里 ``ROTL`` 写成了 ``(x << n) | x >> (32 - n)``：JS 的 ``>>`` 是
  **算术**右移，x 为负数（最高位为 1）时会把符号位补进来。JS 的 ``<<``/``|`` 又会把结果
  截成有符号 int32，所以整套运算是在「有符号 32 位」里跑的。
- 这不是我读错：用该 JS 自己的注释向量校验，标准实现得到
  ``woPrxebr8Xvyo1qG8QxAUA=="``（gm-crypt 的标准结果），而这个页面的 ``encrypt_ecb``
  实际输出 ``ry8R7YUhZ6ZJiUuwmfWnYQ==``。服务端只接受后者——**服务端（Java 的 ``int`` +
  ``>>``）复刻了同一个 bug**。

所以本模块的所有移位都在「有符号 32 位 + 算术右移」下进行，才能和站点对上。
用 Node 跑站点自己的 ``sm4.js`` 做交叉校验的用例见 ``tests/test_mct_culture.py``。
"""

from __future__ import annotations

import base64

_M32 = 0xFFFFFFFF

# GB/T 32907 标准 S 盒
_SBOX: tuple[int, ...] = (
    0xD6, 0x90, 0xE9, 0xFE, 0xCC, 0xE1, 0x3D, 0xB7, 0x16, 0xB6, 0x14, 0xC2, 0x28, 0xFB, 0x2C, 0x05,
    0x2B, 0x67, 0x9A, 0x76, 0x2A, 0xBE, 0x04, 0xC3, 0xAA, 0x44, 0x13, 0x26, 0x49, 0x86, 0x06, 0x99,
    0x9C, 0x42, 0x50, 0xF4, 0x91, 0xEF, 0x98, 0x7A, 0x33, 0x54, 0x0B, 0x43, 0xED, 0xCF, 0xAC, 0x62,
    0xE4, 0xB3, 0x1C, 0xA9, 0xC9, 0x08, 0xE8, 0x95, 0x80, 0xDF, 0x94, 0xFA, 0x75, 0x8F, 0x3F, 0xA6,
    0x47, 0x07, 0xA7, 0xFC, 0xF3, 0x73, 0x17, 0xBA, 0x83, 0x59, 0x3C, 0x19, 0xE6, 0x85, 0x4F, 0xA8,
    0x68, 0x6B, 0x81, 0xB2, 0x71, 0x64, 0xDA, 0x8B, 0xF8, 0xEB, 0x0F, 0x4B, 0x70, 0x56, 0x9D, 0x35,
    0x1E, 0x24, 0x0E, 0x5E, 0x63, 0x58, 0xD1, 0xA2, 0x25, 0x22, 0x7C, 0x3B, 0x01, 0x21, 0x78, 0x87,
    0xD4, 0x00, 0x46, 0x57, 0x9F, 0xD3, 0x27, 0x52, 0x4C, 0x36, 0x02, 0xE7, 0xA0, 0xC4, 0xC8, 0x9E,
    0xEA, 0xBF, 0x8A, 0xD2, 0x40, 0xC7, 0x38, 0xB5, 0xA3, 0xF7, 0xF2, 0xCE, 0xF9, 0x61, 0x15, 0xA1,
    0xE0, 0xAE, 0x5D, 0xA4, 0x9B, 0x34, 0x1A, 0x55, 0xAD, 0x93, 0x32, 0x30, 0xF5, 0x8C, 0xB1, 0xE3,
    0x1D, 0xF6, 0xE2, 0x2E, 0x82, 0x66, 0xCA, 0x60, 0xC0, 0x29, 0x23, 0xAB, 0x0D, 0x53, 0x4E, 0x6F,
    0xD5, 0xDB, 0x37, 0x45, 0xDE, 0xFD, 0x8E, 0x2F, 0x03, 0xFF, 0x6A, 0x72, 0x6D, 0x6C, 0x5B, 0x51,
    0x8D, 0x1B, 0xAF, 0x92, 0xBB, 0xDD, 0xBC, 0x7F, 0x11, 0xD9, 0x5C, 0x41, 0x1F, 0x10, 0x5A, 0xD8,
    0x0A, 0xC1, 0x31, 0x88, 0xA5, 0xCD, 0x7B, 0xBD, 0x2D, 0x74, 0xD0, 0x12, 0xB8, 0xE5, 0xB4, 0xB0,
    0x89, 0x69, 0x97, 0x4A, 0x0C, 0x96, 0x77, 0x7E, 0x65, 0xB9, 0xF1, 0x09, 0xC5, 0x6E, 0xC6, 0x84,
    0x18, 0xF0, 0x7D, 0xEC, 0x3A, 0xDC, 0x4D, 0x20, 0x79, 0xEE, 0x5F, 0x3E, 0xD7, 0xCB, 0x39, 0x48,
)

_FK = (0xA3B1BAC6, 0x56AA3350, 0x677D9197, 0xB27022DC)
_CK = tuple(
    sum(((4 * i + j) * 7 % 256) << (8 * (3 - j)) for j in range(4)) for i in range(32)
)


def _i32(value: int) -> int:
    """按 JS 的位运算语义截成有符号 32 位整数。"""
    value &= _M32
    return value - 0x100000000 if value & 0x80000000 else value


def _rotl(value: int, n: int) -> int:
    """JS ``ROTL``：``(x << n) | x >> (32 - n)``，右移是**算术**右移（见模块注释）。"""
    x = _i32(value)
    shl = _i32((x << n) & _M32)
    shr = _i32(x >> (32 - n))  # Python 的 >> 对负数是算术右移，与 JS 一致
    return _i32((shl & _M32) | (shr & _M32))


def _tau(a: int) -> int:
    return (
        (_SBOX[(a >> 24) & 0xFF] << 24)
        | (_SBOX[(a >> 16) & 0xFF] << 16)
        | (_SBOX[(a >> 8) & 0xFF] << 8)
        | _SBOX[a & 0xFF]
    )


def _sm4_lt(a: int) -> int:
    b = _i32(_tau(a))
    return _i32(b ^ _rotl(b, 2) ^ _rotl(b, 10) ^ _rotl(b, 18) ^ _rotl(b, 24))


def _t_key(a: int) -> int:
    b = _i32(_tau(a))
    return _i32(b ^ _rotl(b, 13) ^ _rotl(b, 23))


def _round_keys(key: bytes) -> list[int]:
    mk = [_i32(int.from_bytes(key[i * 4 : i * 4 + 4], "big")) for i in range(4)]
    k = [_i32(mk[i] ^ _FK[i]) for i in range(4)]
    out: list[int] = []
    for i in range(32):
        nk = _i32(k[i] ^ _t_key(k[i + 1] ^ k[i + 2] ^ k[i + 3] ^ _CK[i]))
        k.append(nk)
        out.append(nk)
    return out


def _block(key: bytes, chunk: bytes, *, decrypt: bool = False) -> bytes:
    # 解密与加密是同一个 Feistel 结构，只是子密钥倒过来用（JS 里就是 ``.reverse()``）
    rk = _round_keys(key)
    if decrypt:
        rk = rk[::-1]
    x = [_i32(int.from_bytes(chunk[i * 4 : i * 4 + 4], "big")) for i in range(4)]
    for i in range(32):
        x.append(_i32(x[i] ^ _sm4_lt(x[i + 1] ^ x[i + 2] ^ x[i + 3] ^ rk[i])))
    words = (x[35], x[34], x[33], x[32])
    return b"".join((w & _M32).to_bytes(4, "big") for w in words)


def _pkcs7(data: bytes) -> bytes:
    pad = 16 - len(data) % 16
    return data + bytes([pad]) * pad


def _unpad(data: bytes) -> bytes:
    if not data:
        return data
    pad = data[-1]
    return data[: len(data) - pad] if 1 <= pad <= 16 else data


def _encrypt_raw(payload: bytes, key: bytes) -> bytes:
    buf = _pkcs7(payload)
    return b"".join(_block(key, buf[i : i + 16]) for i in range(0, len(buf), 16))


def _decrypt_raw(payload: bytes, key: bytes) -> bytes:
    return b"".join(_block(key, payload[i : i + 16], decrypt=True) for i in range(0, len(payload), 16))


def encrypt_b64(text: str, key: str) -> str:
    """前端 ``encrypt_ecb(plaintext, key)`` 的等价物（base64 + 站点的 ``+``→``@`` 替换）。"""
    cipher = base64.b64encode(_encrypt_raw(text.encode("utf-8"), key.encode("utf-8"))).decode()
    return cipher.replace("+", "@").replace("\r", "#").replace("\n", "!")


def decrypt_b64(cipher_text: str, key: str) -> str:
    """前端 ``decrypt_ecb(ciphertext, key)`` 的等价物。"""
    text = cipher_text.replace("@", "+").replace("#", "\r").replace("!", "\n")
    return _unpad(_decrypt_raw(base64.b64decode(text), key.encode("utf-8"))).decode("utf-8")
