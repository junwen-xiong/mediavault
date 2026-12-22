"""FastAPI 应用 — Vue3 SPA + API"""
import os
import time as _time
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

# ── 日志中间件 ──
from starlette.middleware.base import BaseHTTPMiddleware

from components import library as _library
from components import userctx
from components.database.session import NoLibraryError
from components.server.auth import (
    _check_auth_async,
    _console_user,
)
from components.server.auth import (
    router as auth_router,
)
from components.server.config import (
    ROOT,
    _slog,
    _spa_dir,
    log,
    pub,
)
from components.server.routes_album import router as album_router
from components.server.routes_api import router as api_router
from components.server.routes_download import router as download_router
from components.server.routes_home import router as home_router
from components.server.routes_series import router as series_router
from components.server.routes_stream import router as stream_router
from components.server.routes_we import router as we_router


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
        if await _check_auth_async(request):  # 未设密码时恒为 True
            return await call_next(request)
        if path.startswith("/api"):
            return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
        return RedirectResponse(pub("/login"), status_code=302)

# ── 启动 seed：已存在 mediavault/ 目录的用户先就位，不等第一个请求 ──
# 配置/数据在用户目录存在时就应该就位（控制台只建空骨架）。这里只处理**已经存在**
# 的 <CONSOLE_USER_DIR>/<user>/mediavault/：不代建目录、不碰 _recycle、跳过非法用户名。
# junction（xql 的 MediaVault → 全局数据根）按普通目录处理：isdir 为真即可，
# 不 realpath、不删除/重建；它的根里有库时 ensure_user_library 会自然跳过引导。
def seed_user_roots() -> dict:
    root = userctx.user_root_env()
    stats = {"scanned": 0, "seeded": 0, "skipped": 0, "failed": 0}
    try:
        names = sorted(os.listdir(root))
    except OSError as e:
        log.info("用户目录不可读，跳过启动引导 (%s): %s", root, e)
        return stats
    for name in names:
        if name.startswith("_"):        # _recycle 等内部目录
            continue
        data_dir = os.path.join(root, name, "mediavault")
        if not os.path.isdir(data_dir):
            continue
        stats["scanned"] += 1
        if not userctx.validate(name):
            stats["skipped"] += 1
            log.warning("跳过非法用户名目录: %s", os.path.join(root, name))
            continue
        ctx = userctx.resolve(name)
        token = userctx.set_current(ctx)
        try:
            _library.ensure_user_library(ctx)
            stats["seeded"] += 1
        except Exception:
            # 单用户失败不能拖垮服务启动
            stats["failed"] += 1
            log.warning("启动引导用户数据根失败 user=%s dir=%s", name, data_dir,
                        exc_info=True)
        finally:
            userctx.reset(token)
    log.info("启动用户数据根引导: 扫描 %d、就绪 %d、跳过 %d、失败 %d（根=%s）",
             stats["scanned"], stats["seeded"], stats["skipped"], stats["failed"], root)
    return stats


@asynccontextmanager
async def lifespan(app):
    """启动时先完成用户数据根引导，再开始接受请求（文件很小，线程池执行）。"""
    try:
        await run_in_threadpool(seed_user_roots)
    except Exception:
        log.exception("启动用户数据根引导异常（服务继续启动）")
    yield


# ── 创建 app ──
app = FastAPI(title="MediaVault Web", version="3.0", lifespan=lifespan)
app.add_middleware(LogMiddleware)
app.add_middleware(AuthMiddleware)


# ── 用户隔离中间件（最外层） ──
# 控制台网关转发时注入 X-Console-User: <username>，据此把请求级数据根切到
# <CONSOLE_USER_DIR>/<username>/mediavault/。无该头 = 旧的全局数据根行为。
# 该头只在「控制台会话验签通过且已验证用户名 == 头里的用户名」时才被信任：
# 后端端口若可直连，仅凭本服务密码会话或别人的控制台会话都不能切换数据根。
# 用裸 ASGI 而不是 BaseHTTPMiddleware：contextvar 要覆盖整个请求（含流式响应），
# BaseHTTPMiddleware 在内部 task group 里跑 call_next 可能丢上下文。


class UserContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        raw = None
        for k, v in scope.get("headers") or []:
            if k == b"x-console-user":
                raw = v
                break
        if not raw:
            return await self.app(scope, receive, send)
        try:
            username = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            username = raw.decode("latin-1").strip()
        if not userctx.validate(username):
            resp = JSONResponse({"ok": False, "error": "invalid X-Console-User"},
                                status_code=400)
            return await resp(scope, receive, send)

        # 请求头只有在控制台会话验签通过且用户名一致时才可信。控制台验签是阻塞
        # 网络调用，放线程池执行；不一致/无会话直接 403，不静默回退到全局数据根。
        console_user = await run_in_threadpool(_console_user, Request(scope, receive))
        if not console_user or console_user != username:
            resp = JSONResponse(
                {"ok": False, "error": "X-Console-User 未通过控制台会话校验"},
                status_code=403)
            return await resp(scope, receive, send)

        ctx = userctx.resolve(username)
        token = userctx.set_current(ctx)
        try:
            # 首次访问某用户时引导数据根（线程池执行，避免阻塞事件循环）
            await run_in_threadpool(_library.ensure_user_library, ctx)
        except Exception:
            log.exception("初始化用户数据根失败 user=%s dir=%s", username, ctx["data_dir"])
            resp = JSONResponse({"ok": False, "error": "用户数据根初始化失败"},
                                status_code=500)
            return await resp(scope, receive, send)
        try:
            return await self.app(scope, receive, send)
        finally:
            userctx.reset(token)


app.add_middleware(UserContextMiddleware)

# ── 静态文件 ──
_static_dir = os.path.join(ROOT, "web", "static")
if not os.path.isdir(_static_dir):
    os.makedirs(_static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=_static_dir), name="static")

# ── 注册路由 ──
app.include_router(home_router)
app.include_router(stream_router)
app.include_router(album_router)
app.include_router(api_router)
app.include_router(download_router)
app.include_router(we_router)
app.include_router(series_router)
app.include_router(auth_router)

# ── 异常处理 ──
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
    host = os.environ.get("MV_HOST", "127.0.0.1")
    port = int(os.environ.get("MV_PORT", "8000"))
    cur = library.current()
    _slog(f"SERVER START library={cur['name']} path={cur['path']}")
    log.info("Library: %s (%s)", cur['name'], cur['path'])
    log.info("Starting at http://%s:%s", host, port)
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="info")

if __name__ == "__main__":
    main()
