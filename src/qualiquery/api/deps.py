"""认证依赖。

默认关闭（个人本地使用）。开启后同时支持 ``Authorization: Bearer`` 与
``qq_session`` cookie，与参考项目的 ``ymicp_session`` 行为对齐但换了名字。
"""

from __future__ import annotations

from fastapi import Cookie, Depends, Header, HTTPException, Query

from qualiquery.core.config import config
from qualiquery.core.security import parse_session_token

SESSION_COOKIE = "qq_session"


def current_user(
    authorization: str | None = Header(default=None),
    qq_session: str | None = Cookie(default=None),
    token: str | None = Query(default=None),
) -> str | None:
    if not config.auth.enable:
        return None
    session_token = qq_session or token
    if authorization and authorization.lower().startswith("bearer "):
        session_token = authorization[7:].strip()
    if not session_token:
        raise HTTPException(status_code=401, detail="未登录")
    username = parse_session_token(session_token, config.auth.secret)
    if not username:
        raise HTTPException(status_code=401, detail="登录已过期")
    return username


def optional_user(
    authorization: str | None = Header(default=None),
    qq_session: str | None = Cookie(default=None),
    token: str | None = Query(default=None),
) -> str | None:
    """用于 /auth/me：未登录时返回 None，而不是把登录页本身变成 401。"""
    if not config.auth.enable:
        return None
    session_token = qq_session or token
    if authorization and authorization.lower().startswith("bearer "):
        session_token = authorization[7:].strip()
    if not session_token:
        return None
    return parse_session_token(session_token, config.auth.secret)


def require_auth(user: str | None = Depends(current_user)) -> str | None:
    """保护需要登录的接口；认证关闭时保持本地模式兼容。"""
    return user

