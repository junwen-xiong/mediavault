"""FastAPI 应用 — Vue3 SPA + API"""
import os, sys, traceback, time as _time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from components.server.config import (
    ROOT, _spa_dir, log, _slog, _theme_vars,
)

# ── 日志中间件 ──
from starlette.middleware.base import BaseHTTPMiddleware
class LogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = _time.time()
        try:
            response = await call_next(request)
            dt = (_time.time() - start) * 1000
            log.info(f"{request.method} {request.url.path} → {response.status_code} ({dt:.0f}ms)")
            return response
        except Exception:
            dt = (_time.time() - start) * 1000
            log.error(f"{request.method} {request.url.path} → ERROR ({dt:.0f}ms)\n{traceback.format_exc()}")
            raise

# ── 鉴权中间件 ──
from components.server.auth import _check_auth

# 白名单: 登录/健康检查 + SPA 静态资源（页面登录由前端路由守卫处理）
_AUTH_WHITELIST_EXACT = {"/api/login", "/api/ping", "/", "/login", "/index.html"}
_AUTH_WHITELIST_PREFIX = ("/static/", "/app/", "/assets/", "/models/")

class AuthMiddleware(BaseHTTPMiddleware):
    """统一鉴权 — 设了密码后所有路由必须携带有效 session，白名单除外。"""
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if (
            path in _AUTH_WHITELIST_EXACT
            or path.startswith(_AUTH_WHITELIST_PREFIX)
        ):
            return await call_next(request)
        if _check_auth(request):  # 未设密码时恒为 True
            return await call_next(request)
        if path.startswith("/api"):
            return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
        return RedirectResponse("/login", status_code=302)

# ── 创建 app ──
app = FastAPI(title="MediaVault Web", version="3.0")
app.add_middleware(LogMiddleware)
app.add_middleware(AuthMiddleware)

# ── 静态文件 ──
_static_dir = os.path.join(ROOT, "web", "static")
if not os.path.isdir(_static_dir):
    os.makedirs(_static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=_static_dir), name="static")

# ── 注册路由 ──
from components.server.routes_home import router as home_router
from components.server.routes_stream import router as stream_router
from components.server.routes_album import router as album_router
from components.server.routes_api import router as api_router
from components.server.routes_series import router as series_router
from components.server.routes_we import router as we_router
from components.server.auth import router as auth_router

app.include_router(home_router)
app.include_router(stream_router)
app.include_router(album_router)
app.include_router(api_router)
app.include_router(we_router)
app.include_router(series_router)
app.include_router(auth_router)

# ── 异常处理 ──
from components.database.session import NoLibraryError

@app.exception_handler(NoLibraryError)
async def no_library(request: Request, exc: NoLibraryError):
    from fastapi.responses import JSONResponse
    return JSONResponse({"ok": False, "error": str(exc), "code": "no_library"}, status_code=503)

@app.exception_handler(500)
async def server_error(request: Request, exc: Exception):
    tb = traceback.format_exc()
    log.error(f"500 @ {request.url.path}\n{tb}")
    # 绝不能把 traceback 回显给客户端：既泄露服务器路径/变量值，也是一个 XSS 面
    # （异常信息里的文件名/参数会被直接插进 HTML）。完整堆栈只写日志。
    if request.url.path.startswith("/api"):
        return JSONResponse(
            {"ok": False, "error": "服务器内部错误，详见服务端日志"}, status_code=500)
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>500</title>"
        "<h1>500 — Internal Server Error</h1>"
        "<p>服务器内部错误，详见服务端日志。</p>",
        status_code=500)

# 媒体文件路径 — 404 必须是真实 404，不能回退 SPA index.html(200)（视频流/分片/图片加载依赖状态码）
_MEDIA_PATH_PREFIXES = (
    "/stream/", "/hls/", "/stream_transcode/", "/stream_ios/",
    "/raw/", "/download/", "/thumb/",
    "/album_img/", "/album_thumb/",
)

@app.exception_handler(404)
async def not_found(request: Request, exc):
    # API / 媒体文件请求返回 404 JSON
    path = request.url.path
    if path.startswith("/api") or path.startswith(_MEDIA_PATH_PREFIXES):
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    # 其他路径是 SPA 客户端路由（/video /image 等页面），返回 index.html
    index_html = os.path.join(_spa_dir, "index.html")
    if os.path.exists(index_html):
        return FileResponse(index_html)
    return HTMLResponse("404 — Not Found", status_code=404)

# ── Vue3 SPA 挂载到根路径 ──
if os.path.isdir(_spa_dir):
    app.mount("/", StaticFiles(directory=_spa_dir, html=True), name="frontend")

# ── 启动 ──
def main():
    from components import library
    cur = library.current()
    _slog(f"SERVER START library={cur['name']} path={cur['path']}")
    log.info("Library: %s (%s)", cur['name'], cur['path'])
    log.info("Starting at http://0.0.0.0:8000")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")

if __name__ == "__main__":
    main()
