"""登录 / 登出 / 当前用户。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from qualiquery import __version__
from qualiquery.api.deps import SESSION_COOKIE, optional_user
from qualiquery.api.schemas import LoginRequest
from qualiquery.core.config import config
from qualiquery.core.security import is_hashed, new_session_token, verify_password

router = APIRouter(tags=["auth"])


@router.get("/auth/me")
async def me(user: str | None = Depends(optional_user)) -> dict:
    if not config.auth.enable:
        return {"enabled": False, "user": None}
    return {"enabled": True, "user": {"username": user} if user else None}


@router.post("/auth/login")
async def login(payload: LoginRequest, response: Response) -> dict:
    if not config.auth.enable:
        return {"token": "", "user": {"username": payload.username}, "auth_enabled": False}
    account = next((u for u in config.auth.users if u.username == payload.username), None)
    if account is None or not verify_password(payload.password, account.password):
        raise HTTPException(status_code=400, detail="用户名或密码错误")
    token, expires_at = new_session_token(config.auth.secret, account.username, config.auth.session_hours)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=config.auth.session_hours * 3600,
        httponly=True,
        samesite="lax",
    )
    return {"token": token, "user": {"username": account.username}, "expires_at": expires_at, "version": __version__}


@router.post("/auth/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@router.get("/auth/state")
async def auth_state() -> dict:
    users = [
        {"username": u.username, "hashed": is_hashed(u.password)} for u in config.auth.users
    ]
    return {"enabled": config.auth.enable, "users": users}

