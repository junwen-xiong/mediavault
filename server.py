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
import os, sys, json, secrets, mimetypes, re, hashlib, logging, traceback, time as _time
from pathlib import Path
from functools import wraps
from typing import Optional
from datetime import datetime

from fastapi import FastAPI, Request, Query, HTTPException, Depends, Form, Response
from fastapi.responses import (HTMLResponse, FileResponse, StreamingResponse,
                                RedirectResponse, JSONResponse)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn

BASE = os.path.dirname(__file__)
sys.path.insert(0, BASE)

from components.database.video import _connect, get_one, retag_one, update_one, stats as db_stats
from components.database.image import _connect as _img_connect, find_albums
from components import library
from components.tagger import load_tree as _load_tag_tree
import sqlite3 as _sqlite3

# ── 收藏数据库（跨库通用，按 hash 记录）──
_FAV_DB = os.path.join(library.DATA_DIR, "favorites.db")


def _fav_connect():
    conn = _sqlite3.connect(_FAV_DB)
    conn.execute("CREATE TABLE IF NOT EXISTS favorites (hash TEXT PRIMARY KEY, favorited_at TEXT)")
    return conn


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
        "request": request, "error": error,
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
        "request": request, "error": "密码错误",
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
    """根据 ID 查询单条媒体记录。

    Args:
        vid: 媒体记录 ID（字符串形式的整数）。

    Returns:
        媒体记录字典，或 None（未找到）。
    """
    conn = _db_connect()
    row = conn.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def _enrich_media(r: dict, fav_hashes: set = None) -> dict:
    """给数据库原始行补充前端展示所需的派生字段。

    补充字段:
      - tags_list: 标签列表（已解析的 JSON）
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
        r: 数据库查询返回的原始字典（包含 row_factory 字段）。
        fav_hashes: 可选，预加载的收藏 hash 集合，避免逐条查库。

    Returns:
        扩充后的字典（修改原字典并返回，但调用方不应依赖此行为）。
    """
    tags = json.loads(r.get("tags", "[]")) if r.get("tags") else []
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
    r["is_fav"] = (r.get("hash", "") in fav_hashes) if fav_hashes is not None else _is_fav(r.get("hash", ""))
    return r


# ═══════════════════════════════════════════════════════════════
# 排序选项映射
# ═══════════════════════════════════════════════════════════════
# 将 URL 查询参数 sort 的值映射为 SQL ORDER BY 子句。
# tag 排序使用 CASE 表达式自定义优先级：喜欢→无感→不喜欢→未分类

_SORT_OPTIONS = {
    "tag": (
        "CASE tag1 WHEN '喜欢' THEN 0 WHEN '无感' THEN 1 "
        "WHEN '不喜欢' THEN 2 ELSE 3 END, tag2, tag3, tag4, id DESC"
    ),
    "newest":  "id DESC",
    "name":    "path ASC",
    "duration":"duration_min ASC",
    "size":    "file_size DESC",
}


def _get_tag_info() -> dict:
    """加载标签树 + 各分类计数，一次调用返回模板所需全部标签数据。"""
    tag_tree = _load_tag_tree()
    all_tag1 = list(tag_tree.keys())
    t2_set, t3_set = set(), set()
    for types in tag_tree.values():
        for t, methods in types.items():
            t2_set.add(t)
            for m in methods:
                t3_set.add(m)
    all_tag2 = sorted(t2_set)
    all_tag3 = sorted(t3_set)

    count_like = count_neutral = count_dislike = count_all = 0
    try:
        conn = _db_connect()
        cr = conn.execute("SELECT tag1, COUNT(*) FROM videos GROUP BY tag1").fetchall()
        conn.close()
        for row in cr:
            if row[0] == "喜欢": count_like = row[1]
            elif row[0] == "无感": count_neutral = row[1]
            elif row[0] == "不喜欢": count_dislike = row[1]
            count_all += row[1]
    except Exception:
        pass

    return {
        "tag_tree": tag_tree,
        "all_tag1": all_tag1, "all_tag2": all_tag2,
        "all_tag3": all_tag3, "all_tag4": ["短", "长"],
        "count_all": count_all, "count_like": count_like,
        "count_neutral": count_neutral, "count_dislike": count_dislike,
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
        "recent_albums": recent_albums,
        "lib_path": library.current()["path"],
        "has_login": bool(_server_password),
        **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 页面路由：图集列表
# ═══════════════════════════════════════════════════════════════

@app.get("/albums", response_class=HTMLResponse)
async def albums_page(
    request: Request,
    page: int = Query(1, ge=1),
    search: str = Query(""),
    tag1: str = Query(""),
    tag2: str = Query(""),
    tag3: str = Query(""),
    tag4: str = Query(""),
    sort: str = Query("newest"),
):
    """图集列表——分页浏览 albums 表。"""
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    tag_tree = _load_tag_tree()
    albums, total = find_albums(page, PAGE_SIZE, search, tag1, tag2, tag3, tag4, sort)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

    # enrich
    for a in albums:
        a["has_cover"] = bool(a.get("cover") and os.path.exists(a["cover"]))
        try:
            a["size_mb"] = f"{a['file_size']/1024/1024:.1f}MB" if a.get("file_size") else "?"
        except Exception:
            a["size_mb"] = "?"

    # tag counts
    count_all = total
    count_like = count_neutral = count_dislike = 0
    try:
        ic = _img_connect()
        for row in ic.execute("SELECT tag1, COUNT(*) FROM albums GROUP BY tag1").fetchall():
            if row[0] == "喜欢": count_like = row[1]
            elif row[0] == "无感": count_neutral = row[1]
            elif row[0] == "不喜欢": count_dislike = row[1]
        ic.close()
    except Exception:
        pass

    return templates.TemplateResponse(request, "albums.html", {
        "request": request,
        "albums": albums, "total": total,
        "page": page, "total_pages": total_pages,
        "search": search, "tag1": tag1, "tag2": tag2, "tag3": tag3, "tag4": tag4,
        "sort": sort,
        "tag_tree": tag_tree,
        "count_all": count_all, "count_like": count_like,
        "count_neutral": count_neutral, "count_dislike": count_dislike,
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
    tag1: str = Query(""),
    tag2: str = Query(""),
    tag3: str = Query(""),
    tag4: str = Query(""),
    media_type: str = Query(""),
    sort: str = Query("tag"),
    mode: str = Query("search"),
    fav: str = Query(""),  # "search"=文件名搜索 / "tag"=标签筛选
):
    """媒体库首页——媒体卡片网格列表。

    支持以下筛选/排序组合:
      - mode: "search"=文件名搜索模式 / "tag"=标签筛选模式（仿 V2 设计）
      - search: 按路径关键词模糊搜索
      - tag1/tag2/tag3/tag4: 四级标签精确筛选
      - media_type: video 或 image，按扩展名过滤
      - sort: 排序方式

    参数传递到 _render_index 后统一构建 SQL 查询。
    认证失败时自动跳转 /login。
    """
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    try:
        return _render_index(request, page, search, tag1, tag2, tag3, tag4, media_type, sort, mode, fav)
    except Exception:
        log.error(f"index page error: {traceback.format_exc()}")
        raise


def _render_index(request, page, search, tag1, tag2, tag3, tag4, media_type, sort, mode, fav):
    """构建首页数据并渲染模板。

    核心流程:
      1. 动态拼接 SQL WHERE 子句
      2. 先 COUNT(*) 获取总数计算分页
      3. 再 SELECT + ORDER BY + LIMIT/OFFSET 获取当前页数据
      4. _enrich_media 补充展示字段
      5. 读取标签树配置供前端筛选下拉框使用

    Args:
        request: FastAPI 请求对象。
        page: 当前页码（从 1 开始）。
        search: 搜索关键词。
        tag1/tag2/tag3: 标签筛选值（空字符串或"全部"时不筛选）。
        media_type: 媒体类型筛选（"" / "video" / "image"）。
        sort: 排序键名。

    Returns:
        TemplateResponse: 渲染后的 index.html。
    """
    conn = _db_connect()
    sql = "SELECT * FROM videos WHERE 1=1"
    params = []

    # 标签筛选——仅当筛选值非空且非"全部"时加入 AND 条件
    for col, val in [("tag1", tag1), ("tag2", tag2), ("tag3", tag3), ("tag4", tag4)]:
        if val and val != "全部":
            sql += f" AND {col}=?"
            params.append(val)

    # 搜索筛选——使用 LIKE 模糊匹配文件路径
    if search:
        sql += " AND path LIKE ?"
        params.append(f"%{search}%")

    # 媒体类型筛选——按扩展名列表批量 LIKE
    if media_type == "video":
        ext_conds = " OR ".join(["path LIKE ?"] * len(VIDEO_MIME))
        sql += f" AND ({ext_conds})"
        params.extend([f"%{e}" for e in VIDEO_MIME])
    elif media_type == "image":
        ext_conds = " OR ".join(["path LIKE ?"] * len(IMAGE_MIME))
        sql += f" AND ({ext_conds})"
        params.extend([f"%{e}" for e in IMAGE_MIME])

    order_clause = _SORT_OPTIONS.get(sort, _SORT_OPTIONS["tag"])

    # 预加载收藏 hash 集合——一次查库，同时用于筛选和展示，避免逐条 _is_fav() 的 N+1 问题
    fav_hashes = _all_favs()

    # 收藏筛选——在 SQL 层面用 hash IN (...) 过滤，避免全量拉取后内存过滤
    if fav == "1":
        if not fav_hashes:
            conn.close()
            media_list, total, total_pages = [], 0, 1
        else:
            # SQLite 默认参数上限 999，超限时用临时表 JOIN
            _SQLITE_MAX_VARS = 900
            if len(fav_hashes) <= _SQLITE_MAX_VARS:
                placeholders = ",".join(["?"] * len(fav_hashes))
                sql += f" AND hash IN ({placeholders})"
                params.extend(fav_hashes)
            else:
                conn.execute("CREATE TEMP TABLE IF NOT EXISTS _fav_hashes (h TEXT PRIMARY KEY)")
                conn.execute("DELETE FROM _fav_hashes")
                conn.executemany("INSERT INTO _fav_hashes VALUES (?)", [(h,) for h in fav_hashes])
                sql += " AND hash IN (SELECT h FROM _fav_hashes)"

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

    return templates.TemplateResponse(request, "index.html", {
        "request": request,
        "media_list": media_list,
        "total": total,
        "page": page,
        "total_pages": total_pages,
        "search": search,
        "tag1": tag1, "tag2": tag2, "tag3": tag3, "tag4": tag4,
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
    sort: str = Query("tag"),
    tag1: str = Query(""),
    tag2: str = Query(""),
    tag3: str = Query(""),
    tag4: str = Query(""),
    search: str = Query(""),
):
    """视频详情页——播放器 + 元数据 + 自动连播。

    除了渲染 detail.html，还计算"下一个视频"的 ID（保持当前排序/筛选条件），
    供前端实现 afterplay 自动跳转功能。

    Args:
        vid: 视频记录 ID。
        sort/tag1/tag2/tag3/search: 当前列表的筛选排序条件，
            用于定位当前视频在整个列表中的位置和计算下一个视频。
    """
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    r = _get_media(vid)
    if not r:
        return templates.TemplateResponse(request, "404.html", {"request": request},
                                          status_code=404)
    r = _enrich_media(r)

    # ── 查找上一个/下一个视频 + 当前位置 ──
    prev_vid = ""
    next_vid = ""
    pos_info = None
    order_clause = _SORT_OPTIONS.get(sort, _SORT_OPTIONS["tag"])
    conn = _db_connect()
    sql = "SELECT id, path FROM videos WHERE 1=1"
    params = []
    for col, val in [("tag1", tag1), ("tag2", tag2), ("tag3", tag3), ("tag4", tag4)]:
        if val and val != "全部":
            sql += f" AND {col}=?"
            params.append(val)
    if search:
        sql += " AND path LIKE ?"
        params.append(f"%{search}%")

    all_rows = conn.execute(f"{sql} ORDER BY {order_clause}", params).fetchall()
    conn.close()
    all_ids = [r[0] for r in all_rows]
    # 播放列表：id + 文件名
    playlist = [{"id": r[0], "filename": os.path.basename(r[1])} for r in all_rows]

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

    # ── 分类推荐：按 tag1 三个大类各取 8 条 ──
    cat_recs = {}
    for cat in ["喜欢", "无感", "不喜欢"]:
        try:
            conn2 = _db_connect()
            rows2 = conn2.execute(
                "SELECT * FROM videos WHERE tag1=? AND id != ? ORDER BY RANDOM() LIMIT 8",
                (cat, vid)
            ).fetchall()
            conn2.close()
            cat_recs[cat] = [_enrich_media(dict(r2)) for r2 in rows2]
        except Exception:
            cat_recs[cat] = []

    # ── 随机推荐：跨分类各取 4 条 ──
    recs = []
    try:
        conn3 = _db_connect()
        rows3 = conn3.execute(
            "SELECT * FROM videos WHERE id != ? ORDER BY RANDOM() LIMIT 12",
            (vid,)
        ).fetchall()
        conn3.close()
        recs = [_enrich_media(dict(r3)) for r3 in rows3]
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
        "recs": recs,
        "sort": sort,
        "tag1": tag1,
        "tag2": tag2,
        "tag3": tag3,
        "search": search,
        **_theme_vars,
    })


@app.get("/image/{vid}", response_class=HTMLResponse)
async def image_page(request: Request, vid: str):
    """图片详情页——直接显示大图。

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
            "request": request, "media": r, **_theme_vars,
        })
    return templates.TemplateResponse(request, "image_detail.html", {
        "request": request, "media": r, **_theme_vars,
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


@app.get("/stream/{vid}")
async def stream_video(vid: str, request: Request):
    """视频流端点——支持 HTTP Range 请求头。

    这是视频播放的核心端点。浏览器在播放视频时通常会先发一个不带 Range 的
    请求获取文件信息，然后在用户拖拽进度条时发带 Range 的请求。

    无 Range:   返回完整文件（StreamingResponse，逐块读取 1MB）
    有 Range:   解析 bytes=START-END，返回 206 Partial Content

    Args:
        vid: 视频记录 ID。

    Raises:
        HTTPException 404: 记录不存在或文件已删除。
        HTTPException 416: Range 请求头格式无法解析。
    """
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)

    file_path = r["path"]
    file_size = os.path.getsize(file_path)
    mime = _guess_mime(file_path)

    range_header = request.headers.get("range")
    if not range_header:
        # ── 无 Range 请求——返回完整文件 ──
        def iterfile():
            """逐块读取文件的生成器，每次 1MB。"""
            with open(file_path, "rb") as f:
                while chunk := f.read(1024 * 1024):
                    yield chunk

        return StreamingResponse(
            iterfile(), media_type=mime,
            headers={
                "Content-Length": str(file_size),
                "Accept-Ranges": "bytes",
                "Content-Disposition":
                    f'inline; filename="{os.path.basename(file_path)}"',
            },
        )

    # ── 有 Range 请求——返回部分内容 ──
    # 解析 Range: bytes=START-END 格式
    m = re.match(r"bytes=(\d+)-(\d*)", range_header)
    if not m:
        raise HTTPException(status_code=416)

    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else file_size - 1
    end = min(end, file_size - 1)
    chunk_size = end - start + 1

    def range_iter():
        """按 Range 范围读取文件的生成器。"""
        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = chunk_size
            while remaining > 0:
                buf = f.read(min(1024 * 1024, remaining))
                if not buf:
                    break
                remaining -= len(buf)
                yield buf

    return StreamingResponse(
        range_iter(), media_type=mime, status_code=206,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(chunk_size),
            "Accept-Ranges": "bytes",
        },
    )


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


@app.get("/albums/{aid}", response_class=HTMLResponse)
async def album_detail(request: Request, aid: str, tag1: str = Query("")):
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
        # 扫描目录下图片
        import glob as _glob
        img_exts = ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif")
        images = []
        for ext in img_exts:
            images.extend(sorted(_glob.glob(os.path.join(album["path"], ext))))
        return templates.TemplateResponse(request, "album_detail.html", {
            "request": request, "album": album, "images": images,
            "tag1": tag1, "next_aid": next_aid, **_theme_vars,
        })
    except Exception:
        log.error(f"album_detail: {traceback.format_exc()}")
        raise


@app.get("/api/next_album")
async def api_next_album(after: str = Query(""), tag1: str = Query("")):
    """返回下一个图集的基本信息 + 图片列表（供无限滚动预加载）。"""
    try:
        ic = _img_connect()
        sql = "SELECT * FROM albums WHERE id > ?"
        params = [after]
        if tag1:
            sql += " AND tag1=?"
            params.append(tag1)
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
            "images": images,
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
    tag1: str = Query(""),
    tag2: str = Query(""),
    tag3: str = Query(""),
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
        tag1/tag2/tag3: 标签筛选。
    """
    conn = _db_connect()
    sql = "SELECT * FROM videos WHERE 1=1"
    params = []
    for col, val in [("tag1", tag1), ("tag2", tag2), ("tag3", tag3)]:
        if val:
            sql += f" AND {col}=?"
            params.append(val)
    if search:
        sql += " AND path LIKE ?"
        params.append(f"%{search}%")

    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
    offset = (page - 1) * limit
    rows = conn.execute(
        sql + " ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [limit, offset]
    ).fetchall()
    conn.close()

    return {
        "total": total,
        "page": page,
        "limit": limit,
        "items": [_enrich_media(dict(r)) for r in rows],
    }


@app.get("/api/media/{vid}")
async def api_detail(vid: str, sort: str = Query("tag"),
                     tag1: str = Query(""), tag2: str = Query(""),
                     tag3: str = Query(""), tag4: str = Query(""),
                     search: str = Query("")):
    """JSON API — 单条媒体详情，含下一个视频 ID（支持筛选参数）。"""
    r = get_one(vid)
    if not r:
        raise HTTPException(status_code=404)
    r = _enrich_media(dict(r))
    # 找上一个/下一个视频（支持筛选参数，和 video_page 保持一致）
    try:
        order_clause = _SORT_OPTIONS.get(sort, _SORT_OPTIONS["tag"])
        conn = _db_connect()
        sql = "SELECT id FROM videos WHERE 1=1"
        params = []
        for col, val in [("tag1", tag1), ("tag2", tag2), ("tag3", tag3), ("tag4", tag4)]:
            if val and val != "全部":
                sql += f" AND {col}=?"
                params.append(val)
        if search:
            sql += " AND path LIKE ?"
            params.append(f"%{search}%")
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
    """改标签：移文件 + 移封面 + 更新数据库。"""
    try:
        body = await request.json()
        tags = body.get("tags", [])
        ok = retag_one(vid, tags)
        return {"ok": ok}
    except Exception as e:
        log.error("retag failed: %s", e)
        return {"ok": False, "error": str(e)}


@app.post("/api/favorite/{hash_val}")
async def api_favorite(hash_val: str):
    """切换收藏状态（按 hash，跨库通用）。返回 {favorite: true/false}。"""
    try:
        is_fav = _toggle_fav(hash_val)
        return {"ok": True, "favorite": is_fav}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/tag_tree")
async def api_tag_tree():
    """JSON API — 标签树配置。"""
    try:
        cur = library.current()
        cid = cur.get("id", "")
        if not cid:
            return {"tag_tree": {}}
        cfg_path = os.path.join(library.DATA_DIR, cid, "config.json")
        tag_tree = {}
        if os.path.exists(cfg_path):
            with open(cfg_path, encoding="utf-8") as f:
                tag_tree = json.load(f).get("tag_tree", {})
        return {"tag_tree": tag_tree}
    except Exception as e:
        log.error("tag_tree API: %s", e)
        return {"tag_tree": {}, "error": str(e)}


@app.get("/api/stats")
async def api_stats():
    """JSON API — 媒体库统计信息。

    返回总数、按标签分组计数和库路径。
    "by_tags" 按数量降序排列，便于前端生成统计图表。

    Returns:
        {
          "total": 100,
          "by_tags": [{"tag1": ..., "tag2": ..., "tag3": ..., "count": ...}],
          "library_path": "..."
        }
    """
    conn = _db_connect()
    total = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]

    # 按标签组合分组统计
    rows = conn.execute(
        "SELECT tag1, tag2, tag3, COUNT(*) as cnt FROM videos "
        "GROUP BY tag1, tag2, tag3 ORDER BY cnt DESC"
    ).fetchall()
    conn.close()

    return {
        "total": total,
        "by_tags": [
            {"tag1": r[0], "tag2": r[1], "tag3": r[2], "count": r[3]}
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
    return templates.TemplateResponse(request, "404.html", {"request": request},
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
    log.info("Library: %s (%s)", cur['name'], cur['path'])
    log.info("Auth: %s", 'enabled' if _server_password else 'disabled')
    log.info("Starting at http://0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")


if __name__ == "__main__":
    main()
