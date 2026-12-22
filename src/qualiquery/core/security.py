"""密码哈希与会话令牌。

新配置使用 PBKDF2-HMAC-SHA256；旧版本的 ``sha256$salt$hash`` 仍可验证，
以兼容既有 config.yml，同时统一使用 ``hmac.compare_digest`` 做常数时间比较。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

PREFIX = "pbkdf2_sha256"
LEGACY_PREFIX = "sha256"
PBKDF2_ITERATIONS = 310_000


def hash_password(plain: str) -> str:
    """Hash a password with a deliberately slow, salted KDF.

    ``sha256$salt$hash`` remains readable for installations created by older
    releases, but all newly saved passwords use PBKDF2-HMAC-SHA256.
    """
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", plain.encode("utf-8"), salt.encode("ascii"), PBKDF2_ITERATIONS
    ).hex()
    return f"{PREFIX}${PBKDF2_ITERATIONS}${salt}${digest}"


def is_hashed(value: str) -> bool:
    parts = (value or "").split("$")
    if len(parts) == 4 and parts[0] == PREFIX:
        try:
            return int(parts[1]) >= 100_000 and len(parts[3]) == 64
        except ValueError:
            return False
    return len(parts) == 3 and parts[0] == LEGACY_PREFIX and len(parts[2]) == 64


def verify_password(plain: str, stored: str) -> bool:
    if not is_hashed(stored):
        return hmac.compare_digest(plain, stored)
    parts = stored.split("$")
    if parts[0] == PREFIX:
        _, iterations_raw, salt, digest = parts
        candidate = hashlib.pbkdf2_hmac(
            "sha256", plain.encode("utf-8"), salt.encode("ascii"), int(iterations_raw)
        ).hex()
    else:
        _, salt, digest = parts
        candidate = hashlib.sha256(f"{salt}{plain}".encode()).hexdigest()
    return hmac.compare_digest(candidate, digest)


def new_session_token(secret: str, username: str, hours: int) -> tuple[str, int]:
    """返回 (token, 过期时间戳秒)。token 里带签名，无需服务端存储。"""
    expires_at = int(time.time()) + hours * 3600
    nonce = secrets.token_hex(8)
    body = f"{username}.{expires_at}.{nonce}"
    sig = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{sig}", expires_at


def parse_session_token(token: str, secret: str) -> str | None:
    """校验 token，返回 username；无效或过期返回 None。"""
    try:
        username, expires_raw, nonce, sig = token.split(".")
    except ValueError:
        return None
    body = f"{username}.{expires_raw}.{nonce}"
    expected = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(expected, sig):
        return None
    if int(expires_raw) < int(time.time()):
        return None
    return username

