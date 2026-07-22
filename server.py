"""Web 服务 — FastAPI + Jinja2 媒体浏览

该文件是 MediaVault 的 Web 服务端点，通过 FastAPI 提供完整的 LAN 媒体浏览体验。
启动后局域网内任意设备（平板/手机/电脑）均可通过浏览器访问媒体库。

## 架构概览

```
浏览器 (任意设备)          FastAPI Server                SQLite / 文件系统
       │                        │                              │
       ├── GET /                │── HTML index.html             │
       ├── GET /video/{id}      │── HTML detail.html            │
       ├── GET /image/{id}      │── HTML image_detail.html      │
       ├── GET /stream/{id}     │── Range 分块视频流            │
       ├── GET /thumb/{id}      │── JPEG 缩略图 / SVG 占位图    │
       ├── GET /raw/{id}        │── 原始文件                    │
       ├── GET /download/{id}   │── 下载文件                    │
       ├── GET /login           │── HTML 登录表单               │
       ├── POST /login          │── 验证密码，写入 session       │
       ├── GET /api/media       │── JSON 列表                   │
       ├── GET /api/media/{id}  │── JSON 详情                   │
       └── GET /api/stats       │── JSON 统计                   │
```

## 关键设计决策

1. 认证: session-based，密码存于 prefs.json 或 MV_PASSWORD 环境变量，默认 "admin"
2. 视频流: 支持 HTTP Range 请求头，允许浏览器拖拽进度条
3. 排序: 支持 tag/newest/name/duration/size 五种排序模式，tag 排序按喜好程度定制
4. 缩略图: 无缩略图时返回 SVG 占位图，保证页面完整渲染
5. 错误处理: 500 错误返回完整 Python 堆栈跟踪到 HTML，方便调试

## 与桌面端的关系

- 桌面端 (main.py) 通过 subprocess 启停此服务
- 共享同一个 core.database 模块和 SQLite 数据库
- 封面图路径沿用英语标签映射（如 like/real/ai/short）
"""
import os, sys, json, secrets, hashlib, logging, traceback, time as _time, asyncio, subprocess, shutil
from pathlib import Path
from functools import wraps
from typing import Optional
from datetime import datetime

from fastapi import FastAPI, Request, Query, HTTPException, Depends, Form, Response
from fastapi.responses import (HTMLResponse, FileResponse,
                                RedirectResponse, JSONResponse)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn

BASE = os.path.dirname(__file__)
sys.path.insert(0, BASE)

from components.database.video import _connect, get_one, find
from components.database.image import _connect as _img_connect, find_albums
from components import library
from components.tagger import (tag_list, tag_search, tag_get,
                                set_tags_for_video, get_tags_for_video,
                                set_tags_for_album, get_tags_for_album)
import sqlite3 as _sqlite3

# ── 收藏数据库（按库隔离）──
def _fav_path() -> str:
    """返回当前库的 favorites.db 路径。"""
    lid = library.current().get("id", "")
    if lid:
        return os.path.join(library.DATA_DIR, lid, "favorites.db")
    return os.path.join(library.DATA_DIR, "favorites.db")  # fallback


def _fav_connect():
    fp = _fav_path()
    # 从旧全局位置迁移数据
    _migrate_favs(fp)
    conn = _sqlite3.connect(fp)
    conn.execute("CREATE TABLE IF NOT EXISTS favorites (hash TEXT PRIMARY KEY, favorited_at TEXT)")
    return conn


def _migrate_favs(dst: str):
    """如果旧全局 favorites.db 存在且当前库还没有，自动迁移。"""
    if os.path.exists(dst):
        return
    old_fp = os.path.join(library.DATA_DIR, "favorites.db")
    if os.path.exists(old_fp):
        import shutil
        try:
            shutil.copy2(old_fp, dst)
            log.info("[fav] 已从全局迁移收藏数据: %s → %s", old_fp, dst)
        except OSError:
            pass


def _is_fav(hash_val: str) -> bool:
    conn = _fav_connect()
    r = conn.execute("SELECT 1 FROM favorites WHERE hash=?", (hash_val,)).fetchone()
    conn.close()
    return r is not None


def _toggle_fav(hash_val: str) -> bool:
    """切换收藏状态，返回新状态（True=已收藏）。"""
    conn = _fav_connect()
    if _is_fav(hash_val):
        conn.execute("DELETE FROM favorites WHERE hash=?", (hash_val,))
        conn.commit(); conn.close()
        return False
    else:
        conn.execute("INSERT OR REPLACE INTO favorites(hash,favorited_at) VALUES(?,?)",
                     (hash_val, __import__('datetime').datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit(); conn.close()
        return True


def _all_favs() -> set:
    conn = _fav_connect()
    rows = conn.execute("SELECT hash FROM favorites").fetchall()
    conn.close()
    return {r[0] for r in rows}


# ═══════════════════════════════════════════════════════════════
# 日志配置
# ═══════════════════════════════════════════════════════════════
# 同时输出到控制台和 web/server.log 文件，方便远程调试。
# 格式: "HH:MM:SS [LEVEL] 消息"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(BASE, "web", "server.log"), encoding="utf-8"),
    ],
)
log = logging.getLogger("MediaVault")

# 直写日志文件 — 绕过 subprocess stdout 重定向问题
import datetime as _dt
_SLOG_DIR = os.path.join(library.DATA_DIR, "logs")
_SLOG_PATH = os.path.join(_SLOG_DIR, "server.log")
os.makedirs(_SLOG_DIR, exist_ok=True)


def _slog(msg: str):
    """直接写日志文件。"""
    ts = _dt.datetime.now().strftime("%H:%M:%S")
    line = f"{ts} {msg}\n"
    try:
        with open(_SLOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
# 预启动配置
# ═══════════════════════════════════════════════════════════════
# 从 prefs.json 中读取库路径和服务密码。
# 若文件读取失败，回退使用 MV_PASSWORD 环境变量；两者均不可用时默认 "admin"。

PREFS = os.path.join(BASE, "data", "prefs.json")
try:
    with open(PREFS, encoding="utf-8") as f:
        _prefs = json.load(f)
        lib_path = _prefs.get("library_path", "")
        _server_password = _prefs.get("server_password", "admin")
        _web_theme = _prefs.get("web_theme", "dark")
        _web_bg = _prefs.get("web_bg", "none")
        _web_bg_image = _prefs.get("web_bg_image", "")
        _web_bg_fit = _prefs.get("web_bg_fit", "cover")
        _web_bg_opacity = _prefs.get("web_bg_opacity", 0.25)
except Exception:
    lib_path = ""
    _server_password = os.environ.get("MV_PASSWORD", "admin")
    _web_theme, _web_bg, _web_bg_image = "dark", "none", ""
    _web_bg_fit, _web_bg_opacity = "cover", 0.25

# 兼容旧数据：选过图片但背景类型还是默认 none → 自动切到 image
if _web_bg_image and _web_bg == "none":
    _web_bg = "image"

# 拼装背景样式（必须在 _theme_vars 之前计算）
if _web_bg == "image" and _web_bg_image:
    _web_bg_style = f"--custom-bg-image: url({_web_bg_image}); --custom-bg-fit: {_web_bg_fit}; --custom-bg-opacity: {_web_bg_opacity};"
else:
    _web_bg_style = ""

_theme_vars = {"web_theme": _web_theme, "web_bg": _web_bg, "web_bg_style": _web_bg_style}


# ═══════════════════════════════════════════════════════════════
# 日志中间件
# ═══════════════════════════════════════════════════════════════

class LogMiddleware(BaseHTTPMiddleware):
    """请求日志中间件——记录每个 HTTP 请求的方法、路径、状态码和耗时。

    正常完成时记录 INFO 级别；异常时记录 ERROR 级别并附带堆栈跟踪。
    耗时单位为毫秒，精确到整数。
    """

    async def dispatch(self, request: Request, call_next):
        """拦截请求，计时，记录日志，然后返回响应。"""
        start = _time.time()
        try:
            response = await call_next(request)
            dt = (_time.time() - start) * 1000
            log.info(
                f"{request.method} {request.url.path}?{request.url.query}"
                f" → {response.status_code} ({dt:.0f}ms)"
            )
            return response
        except Exception:
            dt = (_time.time() - start) * 1000
            log.error(
                f"{request.method} {request.url.path} → ERROR ({dt:.0f}ms)\n"
                f"{traceback.format_exc()}"
            )
            raise


# ═══════════════════════════════════════════════════════════════
# 常量定义
# ═══════════════════════════════════════════════════════════════

PAGE_SIZE = 50                    # 首页卡片列表每页条目数
SESSION_TIMEOUT = 3600 * 24       # 登录 session 过期时间：24 小时
_sessions: dict[str, float] = {}  # 内存 session 存储：token -> 过期时间戳

# 视频 MIME 映射——用于流式响应 Content-Type 和首页媒体类型筛选
VIDEO_MIME = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".flv": "video/x-flv",
    ".wmv": "video/x-ms-wmv",
    ".ts": "video/mp2t",
    ".rmvb": "application/vnd.rn-realmedia",
    ".webm": "video/webm",
}

# 图片 MIME 映射
IMAGE_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
    ".tiff": "image/tiff",
    ".ico": "image/x-icon",
}


# ═══════════════════════════════════════════════════════════════
# FastAPI 应用初始化
# ═══════════════════════════════════════════════════════════════

app = FastAPI(title="MediaVault Web", version="2.0")
app.add_middleware(LogMiddleware)

# Jinja2 模板目录（web/templates/）
tpl_dir = os.path.join(BASE, "web", "templates")
os.makedirs(tpl_dir, exist_ok=True)
templates = Jinja2Templates(directory=tpl_dir)

# 静态文件（web/static/）
static_dir = os.path.join(BASE, "web", "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")


# ═══════════════════════════════════════════════════════════════
# 认证系统
# ═══════════════════════════════════════════════════════════════
# 简单的 session 认证，使用 secrets.token_hex 生成 token，
# 通过 cookie (mv_token) 在浏览器端保持登录状态。
# 若 _server_password 为空字符串，则跳过认证（全公开访问）。

def _get_token(request: Request) -> Optional[str]:
    """从请求 cookie 中提取 mv_token。"""
    return request.cookies.get("mv_token")


def _check_auth(request: Request) -> bool:
    """检查请求是否已通过认证。

    流程:
      1. 如果未设密码 (_server_password 为空)，直接放行
      2. 从 cookie 获取 token
      3. 检查 token 是否在 _sessions 中且未过期
      4. 过期 token 自动清理

    Returns:
        True: 已登录或无需认证；False: 未登录。
    """
    if not _server_password:
        return True
    token = _get_token(request)
    if not token or token not in _sessions:
        return False
    import time
    if time.time() > _sessions[token]:
        del _sessions[token]
        return False
    return True


def require_auth(request: Request):
    """FastAPI 依赖注入——验证登录状态，未登录时直接抛出 401。

    用法: 在路由参数中加 `_: None = Depends(require_auth)`
    当前版本中未启用此依赖注入方式，而是每个路由手动调用 _check_auth。
    """
    if not _check_auth(request):
        raise HTTPException(status_code=401, detail="需要登录")


# ── 登录路由 ──────────────────────────────────────────────────

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str = Query("")):
    """显示登录页面（login.html）。

    如果已经登录则直接跳转到首页。

    Args:
        error: 可选的错误消息，用于显示密码错误提示。
    """
    if _check_auth(request):
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(request, "login.html", {
        "request": request, "error": error, **_theme_vars,
    })


@app.post("/login")
async def login_action(request: Request, password: str = Form(...)):
    """处理登录表单提交。

    验证密码，成功则生成 token 写入 cookie 并跳转首页；
    失败则重新渲染登录页并显示"密码错误"。

    Args:
        password: 表单字段 password。
    """
    if password == _server_password:
        token = secrets.token_hex(32)
        import time
        _sessions[token] = time.time() + SESSION_TIMEOUT
        resp = RedirectResponse("/", status_code=302)
        resp.set_cookie(
            "mv_token", token, max_age=SESSION_TIMEOUT,
            httponly=True, samesite="lax",
        )
        return resp
    return templates.TemplateResponse(request, "login.html", {
        "request": request, "error": "密码错误", **_theme_vars,
    }, status_code=401)


@app.get("/logout")
async def logout(request: Request):
    """登出——清除 session 和 cookie，跳转登录页。"""
    token = _get_token(request)
    if token and token in _sessions:
        del _sessions[token]
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie("mv_token")
    return resp


# ═══════════════════════════════════════════════════════════════
# 数据库辅助函数
# ═══════════════════════════════════════════════════════════════

def _db_connect():
    """获取数据库连接。

    连接前确保库路径已设置且数据库已初始化。
    每次调用返回新连接，调用方负责关闭。
    """
    # 库已由 library 模块自动加载，无需手动 setup
    return _connect()


def _get_media(vid: str) -> Optional[dict]:
    """根据 ID 查询单条媒体记录（标签已附加为 tags 列表）。

    Args:
        vid: 媒体记录 ID。

    Returns:
        媒体记录字典（含 tags 列表），或 None。
    """
    return get_one(vid)


def _enrich_media(r: dict, fav_hashes: set = None) -> dict:
    """给数据库原始行补充前端展示所需的派生字段。

    补充字段:
      - tags_list: 标签列表（扁平多对多，从 get_one 或 tagger 获取）
      - tags_str:  标签字符串（斜杠分隔的纯文本）
      - filename:  文件名（不含路径）
      - file_exists: 文件是否仍然存在于磁盘
      - size_mb:   文件大小（MB 字符串）
      - duration_str: 时长字符串（M:SS 格式）
      - thumb_url: 缩略图 URL 路径（为空时前端显示占位图）
      - ext:       文件扩展名（小写）
      - is_video:  是否为视频文件
      - is_image:  是否为图片文件

    Args:
        r: 数据库查询返回的原始字典（get_one 已附带 tags 列表）。
        fav_hashes: 可选，预加载的收藏 hash 集合，避免逐条查库。

    Returns:
        扩充后的字典（修改原字典并返回，但调用方不应依赖此行为）。
    """
    # 处理标签——get_one 已附带 tags 列表，否则按 md5 查询
    tags = r.get("tags")
    if tags is None or isinstance(tags, str):
        if r.get("md5"):
            try:
                tag_dicts = get_tags_for_video(r["md5"])
                tags = [t["name"] for t in tag_dicts]
            except Exception:
                tags = []
        else:
            tags = []
    r["tags_list"] = tags
    r["tags_str"] = "/".join(tags) if tags else "未分类"
    r["filename"] = os.path.basename(r["path"])
    r["file_exists"] = os.path.exists(r["path"])
    try:
        r["size_mb"] = (
            f"{r['file_size']/1024/1024:.1f}MB" if r.get("file_size") else "?"
        )
    except Exception:
        r["size_mb"] = "?"
    if r.get("duration_min"):
        mins = int(r["duration_min"])
        secs = int((r["duration_min"] - mins) * 60)
        r["duration_str"] = f"{mins}:{secs:02d}"
    else:
        r["duration_str"] = "?"

    # 缩略图 URL——仅当缩略图文件存在时才生成 /thumb/{id} 链接
    thumb = r.get("thumb", "")
    r["thumb_url"] = f"/thumb/{r['id']}" if (thumb and os.path.exists(thumb)) else ""

    # 文件类型判定
    r["ext"] = os.path.splitext(r["path"])[1].lower()
    r["is_video"] = r["ext"] in VIDEO_MIME
    r["is_image"] = r["ext"] in IMAGE_MIME
    # 收藏判定——传入 fav_hashes 时使用内存查找，否则逐条查库
    r["hash"] = r.get("md5", "")  # 统一为 hash 字段，供 JS 和模板使用
    r["is_fav"] = (r["hash"] in fav_hashes) if fav_hashes is not None else _is_fav(r["hash"])
    return r


# ═══════════════════════════════════════════════════════════════
# 排序选项映射
# ═══════════════════════════════════════════════════════════════
# 将 URL 查询参数 sort 的值映射为 SQL ORDER BY 子句。
# tag 排序使用 CASE 表达式自定义优先级：喜欢→无感→不喜欢→未分类

_SORT_OPTIONS = {
    "newest":  "videos.id DESC",
    "name":    "videos.path ASC",
    "duration":"videos.duration_min ASC",
    "size":    "videos.file_size DESC",
}


def _get_tag_info() -> dict:
    """返回模板所需全部标签数据 + 随机推荐。"""
    import random
    all_tags = tag_list()
    tag_map = {t["name"]: t for t in all_tags}
    count_all = 0
    try:
        conn = _db_connect()
        count_all = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        conn.close()
    except Exception:
        pass

    # 随机推荐: 3个有内容的标签, 各8条视频
    recs = []
    used = [t for t in all_tags if t.get("count", 0) > 0 and t["name"] not in ("无感","不喜欢","垃圾")]
    random.shuffle(used)
    for t in used[:8]:  # 多取几个，避免空的
        if len(recs) >= 3: break
        try:
            conn = _db_connect()
            rows = conn.execute("""
                SELECT v.* FROM videos v
                JOIN video_tag vt ON v.md5 = vt.video_md5
                JOIN tag tg ON vt.tag_id = tg.id
                WHERE tg.name = ? ORDER BY RANDOM() LIMIT 8
            """, (t["name"],)).fetchall()
            conn.close()
            if not rows: continue
            favs = _all_favs()
            recs.append({"tag": t, "videos": [_enrich_media(dict(r), favs) for r in rows]})
        except Exception:
            pass

    return {
        "all_tags": all_tags,
        "tag_map": tag_map,
        "count_all": count_all,
        "recs": recs,
    }


# ═══════════════════════════════════════════════════════════════
# 页面路由：导航主页
# ═══════════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    """导航主页——登录后三大入口：视频/图集/音乐。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    conn = _db_connect()
    video_count = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
    # 最近视频
    recent_videos = []
    try:
        rows = conn.execute(
            "SELECT id, path, thumb, duration_min FROM videos "
            "ORDER BY id DESC LIMIT 8"
        ).fetchall()
        for r in rows:
            has_thumb = bool(r["thumb"] and os.path.exists(r["thumb"]))
            # 取文件名
            fname = os.path.basename(r["path"]) if r["path"] else ""
            # 时长格式化
            d = r["duration_min"] or 0
            dur_str = f"{int(d)}分{int((d%1)*60)}秒" if d > 0 else ""
            recent_videos.append({
                "id": r["id"], "filename": fname,
                "has_thumb": has_thumb, "duration_str": dur_str,
            })
    except Exception:
        log.error(f"recent_videos query failed: {traceback.format_exc()}")
    conn.close()
    # 图集——查 image.db 取总数 + 最近 6 个做封面展示
    image_count = 0
    recent_albums = []
    try:
        ic = _img_connect()
        image_count = ic.execute("SELECT COUNT(*) FROM albums").fetchone()[0]
        rows = ic.execute(
            "SELECT id, name, cover, image_count FROM albums "
            "ORDER BY id DESC LIMIT 6"
        ).fetchall()
        recent_albums = [{
            "id": r["id"], "name": r["name"],
            "has_cover": bool(r["cover"] and os.path.exists(r["cover"])),
            "image_count": r["image_count"],
        } for r in rows]
        ic.close()
    except Exception:
        pass
    return templates.TemplateResponse(request, "home.html", {
        "request": request,
        "video_count": video_count,
        "image_count": image_count,
        "recent_videos": recent_videos,
        "recent_albums": recent_albums,
        "lib_path": library.current()["path"],
        "has_login": bool(_server_password),
        **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 页面路由：系列（视频系列 / 图集系列）
# ═══════════════════════════════════════════════════════════════

@app.get("/series", response_class=HTMLResponse)
async def series_redirect(request: Request):
    """旧路径重定向到视频系列。"""
    return RedirectResponse("/video/series", status_code=302)


@app.get("/video/series", response_class=HTMLResponse)
async def video_series_list(request: Request):
    """视频系列列表 — 含视频的系列。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_list(request, "video")


@app.get("/image/series", response_class=HTMLResponse)
async def image_series_list(request: Request):
    """图集系列列表 — 含图集的系列。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_list(request, "image")


async def _render_series_list(request: Request, item_type: str):
    """渲染系列列表（按类型筛选）。"""
    from components.database.series import list_all_series
    import sqlite3
    all_series = [s for s in list_all_series()
                  if (item_type == "video" and s["video_count"] > 0) or
                     (item_type == "image" and s["image_count"] > 0)]

    vconn = sqlite3.connect(library.current_db())
    vconn.row_factory = sqlite3.Row
    iconn = sqlite3.connect(library._db_path("image"))
    iconn.row_factory = sqlite3.Row

    enriched = []
    for s in all_series:
        thumbs = []
        if item_type == "video":
            rows = vconn.execute(
                "SELECT v.id FROM video_series vs JOIN videos v ON vs.video_id = v.id "
                "WHERE vs.series_name=? ORDER BY vs.sort_order LIMIT 4",
                (s["name"],)).fetchall()
            for r in rows:
                thumbs.append(f"/thumb/{r['id']}")
        else:
            rows = iconn.execute(
                "SELECT a.id FROM image_series is2 JOIN albums a ON is2.album_id = a.id "
                "WHERE is2.series_name=? ORDER BY is2.sort_order LIMIT 4",
                (s["name"],)).fetchall()
            for r in rows:
                thumbs.append(f"/album_thumb/{r['id']}")
        enriched.append({**s, "thumbs": thumbs[:4], "item_type": item_type})
    vconn.close()
    iconn.close()

    return templates.TemplateResponse(request, "series_list.html", {
        "request": request,
        "series_list": enriched,
        "item_type": item_type,
        **_theme_vars,
    })


@app.get("/video/series/{name:path}", response_class=HTMLResponse)
async def video_series_detail(request: Request, name: str):
    """视频系列详情 — 系列内全部视频。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_detail(request, name, "video")


@app.get("/image/series/{name:path}", response_class=HTMLResponse)
async def image_series_detail(request: Request, name: str):
    """图集系列详情 — 系列内全部图集。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_detail(request, name, "image")


async def _render_series_detail(request: Request, name: str, item_type: str):
    """渲染系列详情页（按类型筛选）。"""
    from components.database.series import get_series_items
    items = [it for it in get_series_items(name) if it.get("item_type") == item_type]
    if not items:
        raise HTTPException(status_code=404, detail=f"系列 '{name}' 无{item_type}内容")

    link_base = f"/{item_type}/series/{name}"
    enriched = []
    for i, it in enumerate(items):
        entry = {
            "item_id": it["item_id"], "item_type": it["item_type"],
            "sort_order": it["sort_order"], "ep_num": i + 1,
        }
        if it["item_type"] == "video":
            entry["name"] = it.get("filename", it["item_id"])
            entry["link"] = f"/video/{it['item_id']}?series={name}"
            entry["thumb"] = f"/thumb/{it['item_id']}"
            dur = it.get("duration_min", 0) or 0
            entry["info"] = f"{int(dur)}分{int((dur%1)*60)}秒" if dur > 0 else ""
        else:
            entry["name"] = it.get("name", it["item_id"])
            entry["link"] = f"/image/{it['item_id']}"
            entry["thumb"] = f"/album_thumb/{it['item_id']}"
            cnt = it.get("image_count", 0) or 0
            entry["info"] = f"{cnt}张" if cnt > 0 else ""
        sz = (it.get("file_size", 0) or 0) / (1024 * 1024)
        entry["size"] = f"{sz:.0f}MB" if sz > 0 else ""
        enriched.append(entry)

    return templates.TemplateResponse(request, "series_detail.html", {
        "request": request,
        "series_name": name, "items": enriched, "total": len(enriched),
        "item_type": item_type, "link_base": link_base,
        **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 页面路由：图集列表
# ═══════════════════════════════════════════════════════════════

@app.get("/image", response_class=HTMLResponse)
async def albums_page(
    request: Request,
    page: int = Query(1, ge=1),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
):
    """图集列表——分页浏览 albums 表。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    tag_names = [t.strip() for t in tags.split(",") if t.strip()] or None
    albums, total = find_albums(page, PAGE_SIZE, search, tag_names, sort)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

    # enrich + 标签
    from components.tagger import get_tags_for_album
    for a in albums:
        a["hash"] = a.get("fingerprint", "")
        a["is_fav"] = _is_fav(a["fingerprint"])
        a["has_cover"] = bool(a.get("cover") and os.path.exists(a["cover"]))
        try:
            a["size_mb"] = f"{a['file_size']/1024/1024:.1f}MB" if a.get("file_size") else "?"
        except Exception:
            a["size_mb"] = "?"
        # 附加标签
        try:
            a["tags_list"] = [t["name"] for t in get_tags_for_album(a.get("fingerprint", ""))]
        except Exception:
            a["tags_list"] = []
        a["filename"] = a.get("name", "")
        a["thumb_url"] = f"/album_thumb/{a['id']}" if a.get("cover") and os.path.exists(a["cover"]) else ""

    tag_info = _get_tag_info()

    return templates.TemplateResponse(request, "media_list.html", {
        "request": request,
        "media_type": "image", "items": albums, "total": total,
        "page": page, "total_pages": total_pages,
        "search": search, "tags": tags, "sort": sort,
        **tag_info,
        "has_login": bool(_server_password),
        **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 页面路由：媒体列表
# ═══════════════════════════════════════════════════════════════

@app.get("/video", response_class=HTMLResponse)
async def index(
    request: Request,
    page: int = Query(1, ge=1),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
    mode: str = Query("search"),
    fav: str = Query(""),
    dur_min: str = Query(""),
    dur_max: str = Query(""),
):
    """媒体库首页——媒体卡片网格列表。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    try:
        return _render_index(request, page, search, tags, "video", sort, mode, fav, dur_min, dur_max)
    except Exception:
        log.error(f"index page error: {traceback.format_exc()}")
        raise


def _render_index(request, page, search, tags, media_type, sort, mode, fav,
                  dur_min="", dur_max=""):
    """构建首页数据并渲染模板。"""
    conn = _db_connect()
    sql = "SELECT * FROM videos WHERE 1=1"
    count_sql = "SELECT COUNT(*) FROM videos WHERE 1=1"
    params = []
    count_params = []

    # 时长筛选
    if dur_min:
        sql += " AND duration_min >= ?"; params.append(float(dur_min))
        count_sql += " AND duration_min >= ?"; count_params.append(float(dur_min))
    if dur_max:
        sql += " AND duration_min <= ?"; params.append(float(dur_max))
        count_sql += " AND duration_min <= ?"; count_params.append(float(dur_max))

    # 标签筛选 — 多标签 AND 逻辑
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    if tag_list:
        join_clause = (" JOIN video_tag vt ON videos.md5 = vt.video_md5"
                       " JOIN tag t ON vt.tag_id = t.id")
        sql = f"SELECT videos.* FROM videos{join_clause} WHERE 1=1"
        count_sql = f"SELECT COUNT(DISTINCT videos.md5) FROM videos{join_clause} WHERE 1=1"
        placeholders = ",".join("?" for _ in tag_list)
        sql += f" AND t.name IN ({placeholders})"
        count_sql += f" AND t.name IN ({placeholders})"
        params.extend(tag_list)
        count_params.extend(tag_list)
        sql += f" GROUP BY videos.md5 HAVING COUNT(DISTINCT t.name) = ?"
        count_sql = (f"SELECT COUNT(*) FROM ({count_sql}"
                     f" GROUP BY videos.md5 HAVING COUNT(DISTINCT t.name) = ?)")
        params.append(len(tag_list))
        count_params.append(len(tag_list))

    # 搜索筛选
    if search:
        sql += " AND videos.path LIKE ?"
        count_sql += " AND videos.path LIKE ?"
        params.append(f"%{search}%")
        count_params.append(f"%{search}%")

    # 媒体类型筛选——按扩展名列表批量 LIKE
    if media_type == "video":
        ext_conds = " OR ".join(["videos.path LIKE ?"] * len(VIDEO_MIME))
        sql += f" AND ({ext_conds})"
        params.extend([f"%{e}" for e in VIDEO_MIME])
    elif media_type == "image":
        ext_conds = " OR ".join(["videos.path LIKE ?"] * len(IMAGE_MIME))
        sql += f" AND ({ext_conds})"
        params.extend([f"%{e}" for e in IMAGE_MIME])

    order_clause = _SORT_OPTIONS.get(sort, _SORT_OPTIONS["newest"])

    # 预加载收藏 hash 集合——一次查库，同时用于筛选和展示，避免逐条 _is_fav() 的 N+1 问题
    fav_hashes = _all_favs()

    # 收藏筛选——在 SQL 层面用 hash IN (...) 过滤，避免全量拉取后内存过滤
    if fav == "1":
        if not fav_hashes:
            conn.close()
            tag_info = _get_tag_info()
            return templates.TemplateResponse(request, "media_list.html", {
                "request": request, "media_type": media_type, "items": [], "total": 0,
                "page": 1, "total_pages": 1, "search": search, "tags": tags,
                "dur_min": "", "dur_max": "",
                "sort": sort, "mode": mode, "fav": fav,
                **tag_info, "lib_path": library.current()["path"],
                "has_login": bool(_server_password), **_theme_vars,
            })
        else:
            _SQLITE_MAX_VARS = 900
            if len(fav_hashes) <= _SQLITE_MAX_VARS:
                placeholders = ",".join(["?"] * len(fav_hashes))
                sql += f" AND videos.md5 IN ({placeholders})"
                params.extend(fav_hashes)
            else:
                conn.execute("CREATE TEMP TABLE IF NOT EXISTS _fav_hashes (h TEXT PRIMARY KEY)")
                conn.execute("DELETE FROM _fav_hashes")
                conn.executemany("INSERT INTO _fav_hashes VALUES (?)", [(h,) for h in fav_hashes])
                sql += " AND videos.md5 IN (SELECT h FROM _fav_hashes)"

    # 分页查询：先 COUNT 求总数，再分页查询
    if fav != "1" or fav_hashes:
        count_row = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()
        total = count_row[0] if count_row else 0
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

    if page > total_pages:
        page = total_pages
    offset = (page - 1) * PAGE_SIZE
    rows = conn.execute(
        f"{sql} ORDER BY {order_clause} LIMIT ? OFFSET ?",
        params + [PAGE_SIZE, offset]
    ).fetchall()
    conn.close()

    media_list = [_enrich_media(dict(r), fav_hashes) for r in rows]
    # fav 筛选已在 SQL 中完成，无需二次过滤

    tag_info = _get_tag_info()

    return templates.TemplateResponse(request, "media_list.html", {
        "request": request,
        "media_type": media_type, "items": media_list,
        "total": total,
        "page": page,
        "total_pages": total_pages,
        "search": search,
        "tags": tags,
        "dur_min": dur_min, "dur_max": dur_max,
        "media_type": media_type, "sort": sort, "mode": mode, "fav": fav,
        **tag_info,
        "lib_path": library.current()["path"],
        "has_login": bool(_server_password),
        **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 页面路由：详情页
# ═══════════════════════════════════════════════════════════════

@app.get("/video/{vid}", response_class=HTMLResponse)
async def video_page(
    request: Request,
    vid: str,
    sort: str = Query("newest"),
    tags: str = Query(""),
    search: str = Query(""),
    dur_min: str = Query(""),
    dur_max: str = Query(""),
    fav: str = Query(""),
    series: str = Query(""),
):
    """视频详情页——播放器 + 元数据 + 自动连播。

    如果来自系列页面（series 参数），则播放列表使用系列内视频顺序，
    上一个/下一个在系列内循环。
    """
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    r = _get_media(vid)
    if not r:
        return templates.TemplateResponse(request, "404.html", {"request": request},
                                          status_code=404)
    r = _enrich_media(r)

    # ── 播放列表：系列模式 vs 筛选模式 ──
    prev_vid = ""
    next_vid = ""
    pos_info = None
    playlist = []
    series_name = series

    if series:
        # 系列模式：播放列表 = 系列内全部视频（按 sort_order 排序）
        import sqlite3
        conn = sqlite3.connect(library.current_db())
        conn.row_factory = sqlite3.Row
        srows = conn.execute(
            "SELECT v.id, v.path FROM video_series vs "
            "JOIN videos v ON vs.video_id = v.id "
            "WHERE vs.series_name=? ORDER BY vs.sort_order, vs.id",
            (series,)).fetchall()
        conn.close()
        all_ids = [r2["id"] for r2 in srows]
        playlist = [{"id": r2["id"], "filename": os.path.basename(r2["path"])} for r2 in srows]
        total = len(all_ids)
        for i, vid_id in enumerate(all_ids):
            if vid_id == vid:
                prev_vid = all_ids[i - 1] if i > 0 else ""
                next_vid = all_ids[i + 1] if i + 1 < total else ""
                pos_info = {"pos": i + 1, "total": total,
                           "has_prev": i > 0, "has_next": i + 1 < total}
                break
    else:
        # 筛选模式：按当前筛选/排序条件构建播放列表
        conn = _db_connect()
        params = []
        tag_names = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_names:
            ph = ",".join("?" * len(tag_names))
            sql = ("SELECT videos.id, videos.path FROM videos"
                   " JOIN video_tag vt ON videos.md5 = vt.video_md5"
                   " JOIN tag t ON vt.tag_id = t.id"
                   f" WHERE t.name IN ({ph})"
                   f" GROUP BY videos.md5 HAVING COUNT(DISTINCT t.name) = ?")
            params.extend(tag_names + [len(tag_names)])
        else:
            sql = "SELECT videos.id, videos.path FROM videos WHERE 1=1"
        if search:
            sql += " AND videos.path LIKE ?"
            params.append(f"%{search}%")
        if dur_min:
            sql += " AND videos.duration_min >= ?"
            params.append(float(dur_min))
        if dur_max:
            sql += " AND videos.duration_min <= ?"
            params.append(float(dur_max))
        if fav == "1":
            fav_hashes = _all_favs()
            if fav_hashes:
                ph = ",".join("?" * len(fav_hashes))
                sql += f" AND videos.md5 IN ({ph})"
                params.extend(fav_hashes)
        order_clause = _SORT_OPTIONS.get(sort, _SORT_OPTIONS["newest"])
        all_rows = conn.execute(f"{sql} ORDER BY {order_clause}", params).fetchall()
        conn.close()
        all_ids = [r2[0] for r2 in all_rows]
        playlist = [{"id": r2[0], "filename": os.path.basename(r2[1])} for r2 in all_rows]

        total = len(all_ids)
        for i, vid_id in enumerate(all_ids):
            if vid_id == vid:
                has_prev = i > 0
                has_next = i + 1 < total
                if has_prev:
                    prev_vid = all_ids[i - 1]
                if has_next:
                    next_vid = all_ids[i + 1]
                pos_info = {"pos": i + 1, "total": total, "has_prev": has_prev, "has_next": has_next}
                break

    # 随机 fallback：视频不在当前列表（如从随机推荐进入）或已到列表末尾时，
    # 自动补一个随机视频作为下一个，避免播完循环同一视频
    if not next_vid:
        try:
            conn_fb = _db_connect()
            fb = conn_fb.execute(
                "SELECT id FROM videos WHERE id != ? ORDER BY RANDOM() LIMIT 1",
                (vid,)
            ).fetchone()
            conn_fb.close()
            if fb:
                next_vid = fb[0]
        except Exception:
            pass

    # ── 基于当前视频标签的推荐（3个标签，每标签8条）──
    import random as _random
    video_tags = r.get("tags_list", [])
    cat_recs = {}

    # 当前视频标签随机选3个，不足则补热门标签
    _random.shuffle(video_tags)
    rec_tags = video_tags[:3]
    if len(rec_tags) < 3:
        from components.tagger import tag_list as _tl
        all_t = [t for t in _tl() if t.get("count", 0) > 0 and t["name"] not in rec_tags]
        _random.shuffle(all_t)
        rec_tags += [t["name"] for t in all_t[:3 - len(rec_tags)]]

    for tag_name in rec_tags:
        try:
            conn2 = _db_connect()
            rows2 = conn2.execute(
                "SELECT v.* FROM videos v"
                " JOIN video_tag vt ON v.md5 = vt.video_md5"
                " JOIN tag t ON vt.tag_id = t.id"
                " WHERE t.name = ? AND v.id != ?"
                " ORDER BY RANDOM() LIMIT 8",
                (tag_name, vid)
            ).fetchall()
            conn2.close()
            if rows2:
                cat_recs[tag_name] = [_enrich_media(dict(r2)) for r2 in rows2]
        except Exception:
            pass

    return templates.TemplateResponse(request, "detail.html", {
        "request": request,
        "media": r,
        "prev_vid": prev_vid,
        "next_vid": next_vid,
        "pos_info": pos_info,
        "playlist": playlist,
        "cat_recs": cat_recs,
        "sort": sort,
        "tags": tags,
        "search": search,
        "dur_min": dur_min,
        "dur_max": dur_max,
        "fav": fav,
        "series_name": series_name,
        **_get_tag_info(),
        **_theme_vars,
    })


@app.get("/image_file/{vid}", response_class=HTMLResponse)
async def image_page(request: Request, vid: str):
    """单张图片详情页——直接显示大图。

    使用 image_detail.html 模板，全屏展示图片。
    如果文件已从磁盘删除，回退到 detail.html 模板。

    Args:
        vid: 图片记录 ID。
    """
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    r = _get_media(vid)
    if not r:
        return templates.TemplateResponse(request, "404.html", {"request": request, **_theme_vars},
                                          status_code=404)
    r = _enrich_media(r)
    if not r["file_exists"]:
        return templates.TemplateResponse(request, "detail.html", {
            "request": request, "media": r, **_get_tag_info(), **_theme_vars,
        })
    return templates.TemplateResponse(request, "image_detail.html", {
        "request": request, "media": r, **_get_tag_info(), **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 流媒体 & 文件路由
# ═══════════════════════════════════════════════════════════════

def _guess_mime(fp: str) -> str:
    """根据文件扩展名猜测 MIME 类型。

    优先从 VIDEO_MIME 和 IMAGE_MIME 字典查找，
    找不到时返回通用的 application/octet-stream。

    Args:
        fp: 文件路径。

    Returns:
        MIME 类型字符串。
    """
    ext = os.path.splitext(fp)[1].lower()
    return VIDEO_MIME.get(ext) or IMAGE_MIME.get(ext) or "application/octet-stream"


def _ffmpeg_path() -> tuple[str, str]:
    """返回 (ffmpeg, ffprobe) 路径。"""
    ffmpeg = os.environ.get("FFMPEG_PATH", "")
    if not ffmpeg or not os.path.exists(ffmpeg):
        ffmpeg = shutil.which("ffmpeg") or ""
    if not ffmpeg:
        ffmpeg = r"C:\Users\Administrator\Desktop\ffmpeg-8.1.2-full_build\bin\ffmpeg.exe"
    ffprobe = ffmpeg.replace("ffmpeg.exe", "ffprobe.exe")
    return ffmpeg, ffprobe


# 编码探测缓存：避免同一文件重复 ffprobe
_probe_cache: dict[str, list[str]] = {}


def _probe_codecs(src: str) -> list[str]:
    """ffprobe 获取编码列表，失败返回空列表。结果缓存在内存中。"""
    mtime = os.path.getmtime(src)
    cache_key = f"{src}|{mtime}"
    if cache_key in _probe_cache:
        return _probe_cache[cache_key]

    _, ffprobe = _ffmpeg_path()
    if not ffprobe or not os.path.exists(ffprobe):
        return []
    try:
        probe = subprocess.run(
            [ffprobe, "-v", "quiet", "-show_entries", "stream=codec_name",
             "-of", "csv=p=0", src],
            capture_output=True, timeout=8, encoding="utf-8", errors="replace")
        codecs = probe.stdout.strip().lower().split()
        _probe_cache[cache_key] = codecs
        return codecs
    except subprocess.TimeoutExpired:
        log.warning("[stream] ffprobe timeout: %s", os.path.basename(src)[:60])
        return []
    except Exception as e:
        log.warning("[stream] ffprobe error: %s — %s", os.path.basename(src)[:60], e)
        return []


@app.get("/stream/{vid}")
async def stream_video(vid: str, request: Request):
    """视频流 — 直接返回原始文件。"""
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        _slog(f"[stream] 404 vid={vid}")
        raise HTTPException(status_code=404)

    src = r["path"]
    fname = os.path.basename(src)
    fsize_mb = (os.path.getsize(src) or 0) / (1024 * 1024)
    ext = os.path.splitext(src)[1].lower()
    ua = request.headers.get("user-agent", "")[:80]
    _slog(f"[stream] vid={vid} file={fname[:60]} ext={ext} size={int(fsize_mb)}MB ua={ua}")
    return FileResponse(r["path"], media_type=_guess_mime(r["path"]))


@app.get("/stream_transcode/{vid}")
async def stream_transcode(vid: str, request: Request):
    """转码流 — ffmpeg 转 H.264+AAC，缓存后返回。"""
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)

    src = r["path"]
    lid = library.current_id() or "db1"
    cache_dir = os.path.join(library.DATA_DIR, lid, "stream_cache")
    cache_file = os.path.join(cache_dir, f"{vid}.mp4")

    if os.path.exists(cache_file):
        _slog(f"[transcode] cache hit vid={vid}")
        return FileResponse(cache_file, media_type="video/mp4")

    ffmpeg, _ = _ffmpeg_path()
    if not ffmpeg or not os.path.exists(ffmpeg):
        raise HTTPException(status_code=503, detail="ffmpeg 不可用")

    _slog(f"[transcode] start vid={vid} size={os.path.getsize(src)//1024//1024}MB")
    os.makedirs(cache_dir, exist_ok=True)
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, lambda: subprocess.run(
        [ffmpeg, "-y", "-i", src,
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
         "-threads", "2",
         "-c:a", "aac", "-b:a", "128k",
         "-movflags", "+faststart", cache_file],
        capture_output=True, timeout=600))

    if result.returncode != 0 or not os.path.exists(cache_file):
        err = (result.stderr[-400:] if result.stderr else b"").decode("utf-8", errors="replace")
        _slog(f"[transcode] FAIL vid={vid} {err}")
        raise HTTPException(status_code=500, detail="转码失败")

    _slog(f"[transcode] done vid={vid}")
    return FileResponse(cache_file, media_type="video/mp4")


@app.post("/api/client_log")
async def client_log(request: Request):
    """接收前端 console.log，回传到服务端日志。"""
    try:
        body = await request.json()
        msg = body.get("msg", "")
        ua = request.headers.get("user-agent", "")[:80]
        _slog(f"[client] {msg} | {ua}")
    except Exception as e:
        _slog(f"[client] parse error: {e}")
    return {"ok": True}

@app.get("/api/client_log")
async def client_log_get(request: Request):
    """GET 方式接收前端日志（某些环境下 POST 可能被拦截）。"""
    try:
        msg = request.query_params.get("msg", "")
        ua = request.headers.get("user-agent", "")[:80]
        _slog(f"[client-GET] {msg} | {ua}")
    except Exception as e:
        _slog(f"[client-GET] error: {e}")
    return {"ok": True}


@app.get("/hls_mse_test", response_class=HTMLResponse)
async def hls_mse_test(request: Request):
    """HLS.js MSE 缓冲测试页。"""
    return templates.TemplateResponse(request, "hls_mse_test.html", {
        "request": request, **_theme_vars,
    })


@app.get("/hls_seg/{path:path}")
async def hls_segment(path: str):
    """HLS 片段文件。"""
    fp = os.path.join(library.DATA_DIR, "db1", "hls_mse", path)
    if not os.path.exists(fp):
        raise HTTPException(status_code=404)
    return FileResponse(fp)


# ── 在线设备追踪 ──
_devices: dict[str, float] = {}  # ip → last_seen timestamp


@app.get("/api/ping")
async def ping():
    """延时测试——返回服务端时间戳。"""
    return {"t": _time.time()}


@app.post("/api/heartbeat")
async def heartbeat_post(request: Request):
    """前端心跳，上报设备信息和延迟。"""
    ip = request.client.host if request.client else "?"
    # localhost → 映射为本机局域网 IP
    if ip in ("127.0.0.1", "::1"):
        try:
            import socket
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
        except Exception:
            ip = "本机"
    ua = request.headers.get("user-agent", "")[:120]
    now = _time.time()
    try:
        body = await request.json()
        rtt = round((now - body.get("t", now)) * 1000)  # ms
    except Exception:
        rtt = 0
    # 设备名
    name = ip
    if "iPad" in ua: name = "iPad"
    elif "iPhone" in ua: name = "iPhone"
    elif "Android" in ua: name = "Android"
    elif "Windows" in ua: name = "Windows"
    _devices[ip] = {"last_seen": now, "name": name, "ua": ua, "rtt": rtt}
    # 清理过期
    for k in list(_devices):
        if now - _devices[k]["last_seen"] > 300:
            del _devices[k]
    return {"ok": True, "rtt_ms": rtt}


@app.get("/api/devices")
async def list_devices():
    """查看当前在线设备及延迟。"""
    now = _time.time()
    devices = []
    for ip, info in sorted(_devices.items()):
        if now - info["last_seen"] <= 300:
            devices.append({
                "ip": ip, "name": info.get("name", ip),
                "last_seen": round(now - info["last_seen"]),
                "rtt_ms": info.get("rtt", 0),
            })
    return {"online": len(devices), "devices": devices}


@app.get("/stream_ios/{vid}")
async def stream_video_ios(vid: str, request: Request):
    """iOS 兼容流 — 已合并到 /stream，保留端点兼容旧链接。"""
    return await stream_video(vid, request)


@app.get("/raw/{vid}")
async def raw_file(vid: str):
    """原始文件端点——图片浏览器直接显示，其他类型触发下载。

    适用于 <img> 标签直接引用或浏览器地址栏直接访问。
    使用 FileResponse 自动设置正确的 Content-Type。

    Args:
        vid: 媒体记录 ID。

    Raises:
        HTTPException 404: 记录不存在或文件已删除。
    """
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    mime = _guess_mime(r["path"])
    return FileResponse(r["path"], media_type=mime,
                        filename=os.path.basename(r["path"]))


@app.get("/thumb/{vid}")
async def thumb(vid: str):
    """缩略图端点。

    如果数据库中有缩略图路径且文件存在，返回 JPEG 缩略图。
    否则返回一个内联 SVG 占位图（320x180，深色背景 + 电影图标），
    保证前端页面始终能渲染出完整的卡片布局，不会出现裂图。

    Args:
        vid: 媒体记录 ID。
    """
    r = _get_media(vid)
    if r and r.get("thumb") and os.path.exists(r["thumb"]):
        return FileResponse(r["thumb"], media_type="image/jpeg")

    # SVG 占位图——避免裂图
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" '
        'viewBox="0 0 320 180"><rect fill="#0d1220" width="320" height="180"/>'
        '<text fill="#667788" x="160" y="95" text-anchor="middle" '
        'font-size="40">\U0001f3ac</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/image/{aid}/gallery", response_class=HTMLResponse)
async def album_gallery(request: Request, aid: str, tags: str = Query("")):
    """图集画廊页——纵向滚动浏览"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    try:
        ic = _img_connect()
        r = ic.execute("SELECT * FROM albums WHERE id=?", (aid,)).fetchone()
        next_row = ic.execute("SELECT id FROM albums WHERE id > ? ORDER BY id LIMIT 1", (aid,)).fetchone()
        ic.close()
        if not r:
            return templates.TemplateResponse(request, "404.html", {"request": request, **_theme_vars}, status_code=404)
        album = dict(r)
        album["hash"] = album.get("fingerprint", "")
        album["is_fav"] = _is_fav(album["hash"])
        import glob as _glob
        images = []
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif"):
            images.extend(sorted(_glob.glob(os.path.join(album["path"], ext))))
        return templates.TemplateResponse(request, "album_gallery.html", {
            "request": request, "album": album, "images": images,
            "tags": tags, "next_aid": next_row["id"] if next_row else "",
            **_theme_vars,
        })
    except Exception:
        log.error(f"album_gallery: {traceback.format_exc()}")
        raise

@app.get("/image/{aid}", response_class=HTMLResponse)
async def album_detail(request: Request, aid: str, tags: str = Query("")):
    """图集详情页——纵向展示图集内所有图片。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    try:
        ic = _img_connect()
        r = ic.execute("SELECT * FROM albums WHERE id=?", (aid,)).fetchone()
        # 下一个图集（自动播放用）
        next_row = ic.execute(
            "SELECT id FROM albums WHERE id > ? ORDER BY id LIMIT 1",
            (aid,)
        ).fetchone()
        next_aid = next_row["id"] if next_row else ""
        ic.close()
        if not r:
            return templates.TemplateResponse(request, "404.html",
                {"request": request, **_theme_vars}, status_code=404)
        album = dict(r)
        album["hash"] = album.get("fingerprint", "")
        album["is_fav"] = _is_fav(album["hash"])
        # 附加标签
        try:
            from components.tagger import get_tags_for_album
            album["tags_list"] = [t["name"] for t in get_tags_for_album(album.get("fingerprint", ""))]
        except Exception:
            album["tags_list"] = []
        # 扫描目录下图片
        import glob as _glob
        img_exts = ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif")
        images = []
        for ext in img_exts:
            images.extend(sorted(_glob.glob(os.path.join(album["path"], ext))))
        # 同类推荐：基于图集标签
        cat_recs = {}
        for tag_name in album.get("tags_list", [])[:3]:
            try:
                ic2 = _img_connect()
                rows2 = ic2.execute("""
                    SELECT a.* FROM albums a
                    JOIN album_tag at2 ON a.fingerprint = at2.album_fingerprint
                    JOIN tag t ON at2.tag_id = t.id
                    WHERE t.name = ? AND a.id != ? ORDER BY RANDOM() LIMIT 8
                """, (tag_name, aid)).fetchall()
                ic2.close()
                if rows2:
                    cat_recs[tag_name] = [dict(r2) for r2 in rows2]
            except Exception:
                pass

        return templates.TemplateResponse(request, "album_detail.html", {
            "request": request, "album": album, "images": images,
            "tags": tags, "next_aid": next_aid, "cat_recs": cat_recs,
            **_get_tag_info(), **_theme_vars,
        })
    except Exception:
        log.error(f"album_detail: {traceback.format_exc()}")
        raise


@app.get("/api/next_album")
async def api_next_album(after: str = Query(""), tags: str = Query("")):
    """返回下一个图集的基本信息 + 图片列表（供无限滚动预加载）。"""
    try:
        ic = _img_connect()
        sql = "SELECT * FROM albums WHERE id > ?"
        params = [after]
        tag_names = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_names:
            ph = ",".join("?" * len(tag_names))
            sql += (" AND fingerprint IN ("
                    " SELECT at2.album_fingerprint FROM album_tag at2"
                    " JOIN tag t ON at2.tag_id = t.id"
                    f" WHERE t.name IN ({ph})"
                    " GROUP BY at2.album_fingerprint"
                    f" HAVING COUNT(DISTINCT t.name) = ?"
                    ")")
            params.extend(tag_names + [len(tag_names)])
        r = ic.execute(sql + " ORDER BY id LIMIT 1", params).fetchone()
        ic.close()
        if not r:
            return {"aid": "", "name": "", "image_count": 0, "images": []}
        album = dict(r)
        import glob as _glob
        img_exts = ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif")
        images = []
        for ext in img_exts:
            images.extend(sorted(_glob.glob(os.path.join(album["path"], ext))))
        return {
            "aid": album["id"], "name": album["name"],
            "image_count": album["image_count"],
            "images": [f"/album_img/{album['id']}/{i}" for i in range(len(images))],
        }
    except Exception:
        return {"aid": "", "name": "", "image_count": 0, "images": []}


@app.get("/album_img/{aid}/{idx}")
async def album_img(aid: str, idx: int, full: str = Query("")):
    """图集内单张图片——默认返回缩略图，?full=1 返回原图。"""
    try:
        ic = _img_connect()
        r = ic.execute("SELECT path FROM albums WHERE id=?", (aid,)).fetchone()
        ic.close()
        if not r:
            raise HTTPException(status_code=404)
        import glob as _glob
        img_exts = ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif")
        images = []
        for ext in img_exts:
            images.extend(sorted(_glob.glob(os.path.join(r["path"], ext))))
        if 0 <= idx < len(images):
            fp = images[idx]
            # ?thumb=1 走缩略图，默认走原图
            if full == "thumb":
                thumb_dir = os.path.join(r["path"], ".thumbs")
                thumb_name = os.path.splitext(os.path.basename(fp))[0] + ".jpg"
                thumb_fp = os.path.join(thumb_dir, thumb_name)
                if os.path.exists(thumb_fp):
                    return FileResponse(thumb_fp, media_type="image/jpeg")
            ext = os.path.splitext(fp)[1].lower()
            mime = IMAGE_MIME.get(ext, "image/jpeg")
            return FileResponse(fp, media_type=mime)
    except HTTPException:
        raise
    except Exception:
        pass
    raise HTTPException(status_code=404)


@app.get("/album_thumb/{aid}")
async def album_thumb(aid: str):
    """图集封面缩略图——从 image.db 查 cover 路径，不存在时返回 SVG 占位图。"""
    try:
        ic = _img_connect()
        r = ic.execute("SELECT cover FROM albums WHERE id=?", (aid,)).fetchone()
        ic.close()
        if r and r["cover"] and os.path.exists(r["cover"]):
            ext = os.path.splitext(r["cover"])[1].lower()
            mime = IMAGE_MIME.get(ext, "image/jpeg")
            return FileResponse(r["cover"], media_type=mime)
    except Exception:
        pass
    # SVG 占位图
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" '
        'viewBox="0 0 320 180"><rect fill="#0d1220" width="320" height="180"/>'
        '<text fill="#667788" x="160" y="95" text-anchor="middle" '
        'font-size="40">\U0001f5bc</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/download/{vid}")
async def download_file(vid: str):
    """文件下载端点——始终以 application/octet-stream 触发浏览器下载。

    Args:
        vid: 媒体记录 ID。

    Raises:
        HTTPException 404: 记录不存在或文件已删除。
    """
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    return FileResponse(r["path"], filename=os.path.basename(r["path"]),
                        media_type="application/octet-stream")


# ═══════════════════════════════════════════════════════════════
# REST API 路由（JSON 格式）
# ═══════════════════════════════════════════════════════════════

@app.get("/api/media")
async def api_list(
    page: int = Query(1, ge=1),
    limit: int = Query(50, le=200),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
):
    """JSON API — 媒体列表（支持分页和筛选）。

    返回结构:
    ```json
    {
      "total": 100,
      "page": 1,
      "limit": 50,
      "items": [ { ... enriched media ... } ]
    }
    ```

    Args:
        page: 页码（从 1 开始）。
        limit: 每页条数（最大 200）。
        search: 路径模糊搜索关键词。
        tags: 逗号分隔的标签名列表（AND 逻辑）。
        sort: 排序方式。
    """
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] or None
    items, total = find(page, limit, search, tag_list, sort)
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "items": [_enrich_media(r) for r in items],
    }


@app.get("/api/media/{vid}")
async def api_detail(vid: str, sort: str = Query("newest"),
                     tags: str = Query(""), search: str = Query(""),
                     dur_min: str = Query(""), dur_max: str = Query(""),
                     fav: str = Query("")):
    """JSON API — 单条媒体详情，含下一个视频 ID（支持全部筛选参数）。"""
    r = get_one(vid)
    if not r:
        raise HTTPException(status_code=404)
    r = _enrich_media(dict(r))
    # 找上一个/下一个视频（和 video_page 保持完全一致）
    try:
        conn = _db_connect()
        params = []
        tag_names = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_names:
            ph = ",".join("?" * len(tag_names))
            sql = ("SELECT v.id FROM videos v"
                   " JOIN video_tag vt ON v.md5 = vt.video_md5"
                   " JOIN tag t ON vt.tag_id = t.id"
                   f" WHERE t.name IN ({ph})"
                   f" GROUP BY v.md5 HAVING COUNT(DISTINCT t.name) = ?")
            params.extend(tag_names + [len(tag_names)])
        else:
            sql = "SELECT id FROM videos WHERE 1=1"
        if search:
            sql += " AND videos.path LIKE ?" if not tag_names else " AND v.path LIKE ?"
            params.append(f"%{search}%")
        if dur_min:
            sql += " AND duration_min >= ?"
            params.append(float(dur_min))
        if dur_max:
            sql += " AND duration_min <= ?"
            params.append(float(dur_max))
        if fav == "1":
            fav_hashes = _all_favs()
            if fav_hashes:
                ph = ",".join("?" * len(fav_hashes))
                sql += f" AND md5 IN ({ph})"
                params.extend(fav_hashes)
        order_clause = _SORT_OPTIONS.get(sort, _SORT_OPTIONS["newest"])
        ids = [row[0] for row in conn.execute(f"{sql} ORDER BY {order_clause}", params).fetchall()]
        conn.close()
        for i, vid_id in enumerate(ids):
            if vid_id == vid:
                if i > 0:
                    r["prev_vid"] = ids[i - 1]
                if i + 1 < len(ids):
                    r["next_vid"] = ids[i + 1]
                r["pos"] = i + 1
                r["total"] = len(ids)
                break
    except Exception as e:
        log.warning("api_detail next_vid: %s", e)
    return r


@app.post("/api/media/{vid}/retag")
async def api_retag(vid: str, request: Request):
    """改标签：更新视频的标签（扁平多对多，不移动文件）。"""
    try:
        body = await request.json()
        tags = body.get("tags", [])
        r = get_one(vid)
        if not r:
            return {"ok": False, "error": "视频不存在"}
        set_tags_for_video(r["md5"], tags)
        return {"ok": True}
    except Exception as e:
        log.error("retag failed: %s", e)
        return {"ok": False, "error": str(e)}


@app.post("/api/album/{aid}/retag")
async def api_album_retag(aid: str, request: Request):
    """改图集标签"""
    try:
        body = await request.json()
        tags = body.get("tags", [])
        from components.database.image import get_album
        a = get_album(aid)
        if not a:
            return {"ok": False, "error": "图集不存在"}
        set_tags_for_album(a["fingerprint"], tags)
        return {"ok": True}
    except Exception as e:
        log.error("album retag failed: %s", e)
        return {"ok": False, "error": str(e)}

@app.post("/api/favorite/{hash_val}")
async def api_favorite(hash_val: str):
    """切换收藏状态（按 hash，跨库通用）。返回 {favorite: true/false}。"""
    try:
        is_fav = _toggle_fav(hash_val)
        return {"ok": True, "favorite": is_fav}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/tags")
async def api_tags():
    """JSON API — 所有标签列表（含使用计数）。"""
    try:
        all_tags = tag_list()
        return {"tags": all_tags}
    except Exception as e:
        log.error("tags API: %s", e)
        return {"tags": [], "error": str(e)}


@app.get("/api/stats")
async def api_stats():
    """JSON API — 媒体库统计信息。

    返回总数、按标签计数和库路径。
    "by_tags" 是每个标签及其在视频中的使用次数（降序）。

    Returns:
        {
          "total": 100,
          "by_tags": [{"name": "喜欢", "count": 50}, ...],
          "library_path": "..."
        }
    """
    conn = _db_connect()
    total = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]

    # 按标签统计视频数量（扁平多对多）
    rows = conn.execute("""
        SELECT t.name, COUNT(DISTINCT vt.video_md5) as cnt
        FROM tag t
        JOIN video_tag vt ON t.id = vt.tag_id
        GROUP BY t.name
        ORDER BY cnt DESC
    """).fetchall()
    conn.close()

    return {
        "total": total,
        "by_tags": [
            {"name": r[0], "count": r[1]}
            for r in rows
        ],
        "library_path": lib_path,
    }


# ═══════════════════════════════════════════════════════════════
# 异常处理
# ═══════════════════════════════════════════════════════════════

@app.exception_handler(500)
async def server_error(request: Request, exc: Exception):
    """500 内部错误处理器——返回完整 Python 堆栈跟踪的 HTML 页面。

    调试友好：将完整的 traceback 嵌入 HTML 页面，方便开发者直接
    在浏览器中查看错误详情。

    Args:
        request: 引发异常的请求。
        exc: 异常对象。
    """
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
    """404 页面未找到处理器——渲染 404.html 模板。"""
    return templates.TemplateResponse(request, "404.html", {"request": request, **_theme_vars},
                                      status_code=404)


@app.exception_handler(401)
async def unauthorized(request: Request, exc):
    """401 未授权处理器——跳转到登录页。"""
    return RedirectResponse("/login", status_code=302)


# ═══════════════════════════════════════════════════════════════
# 启动入口
# ═══════════════════════════════════════════════════════════════

def main():
    """启动 Uvicorn 服务器，监听 0.0.0.0:8000。

    启动前打印库路径和认证状态到控制台，方便确认配置。

    可通过桌面端 main.py 的 ServerPage 的 subprocess 启停，
    也可直接 `python server.py` 独立运行。
    """
    cur = library.current()
    _slog(f"SERVER START library={cur['name']} path={cur['path']} auth={'on' if _server_password else 'off'}")
    log.info("Library: %s (%s)", cur['name'], cur['path'])
    log.info("Auth: %s", 'enabled' if _server_password else 'disabled')
    log.info("Starting at http://0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")


if __name__ == "__main__":
    main()
