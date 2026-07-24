"""FastAPI 应用组装 + 异常处理 + 启动"""
import os, sys, traceback, time as _time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from components.server.config import (
    ROOT, static_dir, _spa_dir, templates, _theme_vars, log, _slog,
)

# ── 日志中间件 ──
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


# ── 创建 app ──
app = FastAPI(title="MediaVault Web", version="3.0")
app.add_middleware(LogMiddleware)

# 挂载静态文件
app.mount("/static", StaticFiles(directory=static_dir), name="static")

# ── 注册鉴权 (Jinja2登录) ──
from components.server.auth import register_jinja_auth
register_jinja_auth(app)

# ── 注册路由 ──
from components.server.routes_home import router as home_router
from components.server.routes_media import router as media_router
from components.server.routes_series import router as series_router
from components.server.routes_stream import router as stream_router
from components.server.routes_album import router as album_router
from components.server.routes_api import router as api_router

app.include_router(home_router)
app.include_router(media_router)
app.include_router(series_router)
app.include_router(stream_router)
app.include_router(album_router)
app.include_router(api_router)

# ── HLS MSE 测试页 ──
@app.get("/hls_mse_test", response_class=HTMLResponse)
async def hls_mse_test(request: Request):
    return templates.TemplateResponse(request, "hls_mse_test.html", {
        "request": request, **_theme_vars,
    })


# ── 异常处理 ──
@app.exception_handler(500)
async def server_error(request: Request, exc: Exception):
    tb = traceback.format_exc()
    log.error(f"500 @ {request.url.path}\n{tb}")
    return HTMLResponse(
        f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="UTF-8"><title>500 — MediaVault</title>
<style>
body {{ font-family: 'Microsoft YaHei',sans-serif; background:#0a0e17; color:#ccd6e0; padding:20px; }}
h1 {{ color:#e94560; }} pre {{ background:#0d1220; padding:16px; border-radius:8px; overflow:auto; font-size:12px; color:#667788; max-height:70vh; }}
</style></head><body>
<h1>500 — 服务器内部错误</h1>
<p>请求: {request.method} {request.url.path}</p>
<pre>{tb}</pre>
</body></html>""",
        status_code=500,
    )


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/app"):
        if os.path.exists(_spa_dir):
            index_html = os.path.join(_spa_dir, "index.html")
            if os.path.exists(index_html):
                return FileResponse(index_html)
    return templates.TemplateResponse(request, "404.html",
                                      {"request": request, **_theme_vars}, status_code=404)


@app.exception_handler(401)
async def unauthorized(request: Request, exc):
    return RedirectResponse("/login", status_code=302)


# ── Vue3 SPA 挂载 ──
if os.path.isdir(_spa_dir):
    app.mount("/app", StaticFiles(directory=_spa_dir, html=True), name="frontend")


# ── 启动 ──
def main():
    from components import library
    cur = library.current()
    _slog(f"SERVER START library={cur['name']} path={cur['path']} "
          f"auth={'on' if True else 'off'}")
    log.info("Library: %s (%s)", cur['name'], cur['path'])
    log.info("Starting at http://0.0.0.0:8000")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")


if __name__ == "__main__":
    main()
