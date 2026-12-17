"""鉴权 — session / 登录 / 登出

单点登录：同主机上控制台（8300）登录后，浏览器会带着 `console_session` cookie 访问本服务
（cookie 不按端口隔离）。本服务没有 mv_token 时，把该 cookie 转给控制台
`GET /api/auth/verify` 校验，通过即视为已登录 —— 于是「控制台账号」成为唯一门禁，
本服务的密码页退化为兜底。可用 MV_CONSOLE_VERIFY 环境变量改地址，置空则关闭。
"""
import os
import time
import urllib.request
from typing import Optional
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from components.server.config import (
    _server_password, SESSION_TIMEOUT, pub,
)

_sessions: dict[str, float] = {}

CONSOLE_COOKIE = "console_session"
CONSOLE_VERIFY_URL = os.environ.get(
    "MV_CONSOLE_VERIFY", "http://127.0.0.1:8300/api/auth/verify"
)
_SSO_TTL = 20.0
_sso_cache: dict[str, tuple[float, bool]] = {}

router = APIRouter()


def _get_token(request: Request) -> Optional[str]:
    return request.cookies.get("mv_token")


def _console_ok(request: Request) -> bool:
    """控制台登录态校验（带 20s 内存缓存，避免每个请求都打控制台）。"""
    if not CONSOLE_VERIFY_URL:
        return False
    token = request.cookies.get(CONSOLE_COOKIE)
    if not token:
        return False
    now = time.time()
    hit = _sso_cache.get(token)
    if hit and hit[0] > now:
        return hit[1]
    ok = False
    try:
        req = urllib.request.Request(
            CONSOLE_VERIFY_URL,
            headers={"Cookie": f"{CONSOLE_COOKIE}={token}"},
        )
        with urllib.request.urlopen(req, timeout=2) as resp:
            ok = resp.status == 200
    except Exception:
        ok = False
    _sso_cache[token] = (now + _SSO_TTL, ok)
    if len(_sso_cache) > 256:
        for key in [k for k, v in _sso_cache.items() if v[0] <= now]:
            _sso_cache.pop(key, None)
    return ok


def _check_auth(request: Request) -> bool:
    if not _server_password:
        return True
    token = _get_token(request)
    if token and token in _sessions:
        if time.time() > _sessions[token]:
            del _sessions[token]
        else:
            return True
    return _console_ok(request)


@router.get("/api/session")
async def session_state(request: Request):
    """前端启动探针：控制台 SSO 放行后没有 mv_token，靠这个接口告诉 SPA「已登录」。

    附带 user/isolated 只用于前端显示与排查（数据根隔离由请求头驱动，前端不需要传）。
    """
    from components import userctx
    ctx = userctx.current() or {}
    return {
        "ok": True,
        "authed": _check_auth(request),
        "user": ctx.get("user", ""),
        "isolated": bool(ctx),
    }


@router.get("/logout")
async def logout(request: Request):
    token = _get_token(request)
    if token and token in _sessions:
        del _sessions[token]
    resp = RedirectResponse(pub("/login"), status_code=302)
    resp.delete_cookie("mv_token")
    return resp
