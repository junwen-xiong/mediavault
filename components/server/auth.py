"""鉴权 — session / 登录 / 登出"""
import time
from typing import Optional
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from components.server.config import (
    _server_password, SESSION_TIMEOUT,
)

_sessions: dict[str, float] = {}

router = APIRouter()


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


@router.get("/logout")
async def logout(request: Request):
    token = _get_token(request)
    if token and token in _sessions:
        del _sessions[token]
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie("mv_token")
    return resp
