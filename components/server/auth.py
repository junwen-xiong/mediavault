"""鉴权 — session / 登录 / 登出

单点登录：同主机上控制台（8300）登录后，浏览器会带着 `console_session` cookie 访问本服务
（cookie 不按端口隔离）。本服务没有 mv_token 时，把该 cookie 转给控制台
`GET /api/auth/verify` 校验，通过即视为已登录 —— 于是「控制台账号」成为唯一门禁，
本服务的密码页退化为兜底。可用 MV_CONSOLE_VERIFY 环境变量改地址，置空则关闭。
"""
import json
import os
import time
import urllib.request
from typing import Optional
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from components.server.config import (
    _server_password, SESSION_TIMEOUT, pub,
)

_sessions: dict[str, float] = {}

CONSOLE_COOKIE = "console_session"
CONSOLE_VERIFY_URL = os.environ.get(
    "MV_CONSOLE_VERIFY", "http://127.0.0.1:8300/api/auth/verify"
)
_SSO_TTL = 20.0
# token -> (过期时间, 控制台已认证用户名)；"" 表示校验失败（同样缓存，避免反复打控制台）
_sso_cache: dict[str, tuple[float, str]] = {}

router = APIRouter()


def _get_token(request: Request) -> Optional[str]:
    return request.cookies.get("mv_token")


def _verify_console_token(token: str) -> str:
    """把 console_session 转给控制台 /api/auth/verify，返回已验证用户名；失败返回 ""。"""
    if not token or not CONSOLE_VERIFY_URL:
        return ""
    try:
        req = urllib.request.Request(
            CONSOLE_VERIFY_URL,
            headers={"Cookie": f"{CONSOLE_COOKIE}={token}"},
        )
        with urllib.request.urlopen(req, timeout=2) as resp:
            if resp.status != 200:
                return ""
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return ""
    if not isinstance(data, dict) or not data.get("ok"):
        return ""
    user = data.get("user")
    if not isinstance(user, dict):
        return ""
    return str(user.get("username") or "").strip()


def _console_user(request: Request) -> str:
    """控制台登录态校验（20s 内存缓存），返回控制台已验证的用户名；失败返回 ""。

    `MV_CONSOLE_VERIFY` 置空则关闭控制台单点登录。
    """
    if not CONSOLE_VERIFY_URL:
        return ""
    token = request.cookies.get(CONSOLE_COOKIE)
    if not token:
        return ""
    now = time.time()
    hit = _sso_cache.get(token)
    if hit and hit[0] > now:
        return hit[1]
    username = _verify_console_token(token)
    _sso_cache[token] = (now + _SSO_TTL, username)
    if len(_sso_cache) > 256:
        for key in [k for k, v in _sso_cache.items() if v[0] <= now]:
            _sso_cache.pop(key, None)
    return username


def _console_ok(request: Request) -> bool:
    """控制台登录态是否有效（兼容旧调用方）。"""
    return bool(_console_user(request))


def _auth_by_session(request: Request) -> bool:
    """未设密码放行，或带有效 mv_token 会话；不访问网络。"""
    if not _server_password:
        return True
    token = _get_token(request)
    if token and token in _sessions:
        if time.time() > _sessions[token]:
            del _sessions[token]
        else:
            return True
    return False


def _check_auth(request: Request) -> bool:
    if _auth_by_session(request):
        return True
    return _console_ok(request)


async def _check_auth_async(request: Request) -> bool:
    """AuthMiddleware 用：本地会话直接判断；控制台验签放线程池，不阻塞事件循环。"""
    if _auth_by_session(request):
        return True
    return bool(await run_in_threadpool(_console_user, request))


@router.get("/api/session")
async def session_state(request: Request):
    """前端启动探针：控制台 SSO 放行后没有 mv_token，靠这个接口告诉 SPA「已登录」。

    附带 user/isolated 只用于前端显示与排查（数据根隔离由请求头驱动，前端不需要传）。
    """
    from components import userctx
    ctx = userctx.current() or {}
    return {
        "ok": True,
        "authed": await _check_auth_async(request),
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
