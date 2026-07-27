"""鉴权 — session / 登录 / 登出"""
import secrets, time
from typing import Optional
from fastapi import Request, Form, Query, Depends
from fastapi.responses import RedirectResponse, JSONResponse

from components.server.config import (
    _server_password, SESSION_TIMEOUT,
)

_sessions: dict[str, float] = {}


def _get_token(request: Request) -> Optional[str]:
    return request.cookies.get("mv_token")


def _check_auth(request: Request) -> bool:
    if not _server_password:
        return True
    token = _get_token(request)
    if not token or token not in _sessions:
        return False
    if time.time() > _sessions[token]:
        del _sessions[token]
        return False
    return True



    @app.get("/logout")
    async def logout(request: Request):
        token = _get_token(request)
        if token and token in _sessions:
            del _sessions[token]
        resp = RedirectResponse("/login", status_code=302)
        resp.delete_cookie("mv_token")
        return resp


# ── API 鉴权依赖 ──
def require_auth(request: Request):
    if not _check_auth(request):
        from fastapi import HTTPException
        raise HTTPException(status_code=401)
    return True
