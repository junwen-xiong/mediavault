"""Web 服务 — FastAPI + Jinja2 媒体浏览 (SQLModel)"""

import os, sys, json, secrets, hashlib, logging, traceback, time as _time, asyncio, subprocess, shutil
from pathlib import Path
from functools import wraps
from typing import Optional
from datetime import datetime

from fastapi import FastAPI, Request, Query, HTTPException, Depends, Form, Response
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn

BASE = os.path.dirname(__file__)
sys.path.insert(0, BASE)

from components import library
from components.models import Video, VideoTag, VideoTagLink, Album, ImageTag, AlbumTagLink
from components.database.video import get_one, find, SORT_MAP as VIDEO_SORT
from components.database.image import find_albums, get_album, SORT_MAP as IMAGE_SORT
from components.database.session import get_session
from components.tagger import (
    tag_list, tag_search, tag_get,
    set_tags_for_video, get_tags_for_video,
    set_tags_for_album, get_tags_for_album,
)
from sqlmodel import select, func, or_

# ── 收藏数据库 ──
def _fav_path() -> str:
    lid = library.current().get("id", "")
    if lid:
        return os.path.join(library.DATA_DIR, lid, "favorites.db")
    return os.path.join(library.DATA_DIR, "favorites.db")


def _fav_connect():
    import sqlite3 as _s
    fp = _fav_path()
    _migrate_favs(fp)
    conn = _s.connect(fp)
    conn.execute("CREATE TABLE IF NOT EXISTS favorites (hash TEXT PRIMARY KEY, favorited_at TEXT)")
    return conn


def _migrate_favs(dst: str):
    if os.path.exists(dst):
        return
    old_fp = os.path.join(library.DATA_DIR, "favorites.db")
    if os.path.exists(old_fp):
        try:
            shutil.copy2(old_fp, dst)
            log.info("[fav] 已从全局迁移: %s → %s", old_fp, dst)
        except OSError:
            pass


def _is_fav(hash_val: str) -> bool:
    conn = _fav_connect()
    r = conn.execute("SELECT 1 FROM favorites WHERE hash=?", (hash_val,)).fetchone()
    conn.close()
    return r is not None


def _toggle_fav(hash_val: str) -> bool:
    conn = _fav_connect()
    if _is_fav(hash_val):
        conn.execute("DELETE FROM favorites WHERE hash=?", (hash_val,))
        conn.commit(); conn.close()
        return False
    else:
        conn.execute("INSERT OR REPLACE INTO favorites(hash,favorited_at) VALUES(?,?)",
                     (hash_val, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit(); conn.close()
        return True


def _all_favs() -> set:
    conn = _fav_connect()
    rows = conn.execute("SELECT hash FROM favorites").fetchall()
    conn.close()
    return {r[0] for r in rows}


# ═══════════════════════════════════════════════════════════════
# 日志
# ═══════════════════════════════════════════════════════════════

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

import datetime as _dt
_SLOG_DIR = os.path.join(library.DATA_DIR, "logs")
_SLOG_PATH = os.path.join(_SLOG_DIR, "server.log")
os.makedirs(_SLOG_DIR, exist_ok=True)


def _slog(msg: str):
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

if _web_bg_image and _web_bg == "none":
    _web_bg = "image"

if _web_bg == "image" and _web_bg_image:
    _web_bg_style = f"--custom-bg-image: url({_web_bg_image}); --custom-bg-fit: {_web_bg_fit}; --custom-bg-opacity: {_web_bg_opacity};"
else:
    _web_bg_style = ""

_theme_vars = {"web_theme": _web_theme, "web_bg": _web_bg, "web_bg_style": _web_bg_style}


# ═══════════════════════════════════════════════════════════════
# 日志中间件
# ═══════════════════════════════════════════════════════════════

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


# ═══════════════════════════════════════════════════════════════
# 常量
# ═══════════════════════════════════════════════════════════════

PAGE_SIZE = 50
SESSION_TIMEOUT = 3600 * 24
_sessions: dict[str, float] = {}

VIDEO_MIME = {
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo", ".flv": "video/x-flv", ".wmv": "video/x-ms-wmv",
    ".ts": "video/mp2t", ".rmvb": "application/vnd.rn-realmedia", ".webm": "video/webm",
}

IMAGE_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif",
    ".tiff": "image/tiff", ".ico": "image/x-icon",
}


# ═══════════════════════════════════════════════════════════════
# FastAPI 应用
# ═══════════════════════════════════════════════════════════════

app = FastAPI(title="MediaVault Web", version="3.0")
app.add_middleware(LogMiddleware)

tpl_dir = os.path.join(BASE, "web", "templates")
os.makedirs(tpl_dir, exist_ok=True)
templates = Jinja2Templates(directory=tpl_dir)

static_dir = os.path.join(BASE, "web", "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")


# ═══════════════════════════════════════════════════════════════
# 认证
# ═══════════════════════════════════════════════════════════════

def _get_token(request: Request) -> Optional[str]:
    return request.cookies.get("mv_token")


def _check_auth(request: Request) -> bool:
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


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str = Query("")):
    if _check_auth(request):
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(request, "login.html", {
        "request": request, "error": error, **_theme_vars,
    })


@app.post("/login")
async def login_action(request: Request, password: str = Form(...)):
    if password == _server_password:
        token = secrets.token_hex(32)
        import time
        _sessions[token] = time.time() + SESSION_TIMEOUT
        resp = RedirectResponse("/", status_code=302)
        resp.set_cookie("mv_token", token, max_age=SESSION_TIMEOUT,
                        httponly=True, samesite="lax")
        return resp
    return templates.TemplateResponse(request, "login.html", {
        "request": request, "error": "密码错误", **_theme_vars,
    }, status_code=401)


@app.get("/logout")
async def logout(request: Request):
    token = _get_token(request)
    if token and token in _sessions:
        del _sessions[token]
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie("mv_token")
    return resp


@app.post("/api/login")
async def api_login(request: Request):
    """SPA 登录接口 — 返 JSON + set cookie"""
    try:
        body = await request.json()
        password = body.get("password", "")
    except Exception:
        return JSONResponse({"ok": False, "error": "无效请求"}, status_code=400)
    if password == _server_password:
        token = secrets.token_hex(32)
        import time
        _sessions[token] = time.time() + SESSION_TIMEOUT
        resp = JSONResponse({"ok": True})
        resp.set_cookie("mv_token", token, max_age=SESSION_TIMEOUT,
                        httponly=True, samesite="lax")
        return resp
    return JSONResponse({"ok": False, "error": "密码错误"}, status_code=401)


# ═══════════════════════════════════════════════════════════════
# 数据库辅助
# ═══════════════════════════════════════════════════════════════

def _get_media(vid: str) -> Optional[dict]:
    return get_one(vid)


def _user_tags(tag_dicts: list[dict]) -> list[str]:
    """过滤技术标签，只返回用户标签名。"""
    return [t["name"] for t in tag_dicts if t.get("tag_type") != "technical"]


def _enrich_media(r: dict, fav_hashes: set = None) -> dict:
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
    # 技术标签（h264/1080p/无音频等）不显示在卡片/详情里
    try:
        tag_dicts = get_tags_for_video(r.get("md5", ""))
        user_tags = [t["name"] for t in tag_dicts if t.get("tag_type") != "technical"]
        if user_tags:
            tags = user_tags
    except Exception:
        pass
    r["tags_list"] = tags
    r["tags_str"] = "/".join(tags) if tags else "未分类"
    r["filename"] = os.path.basename(r["path"])
    r["file_exists"] = os.path.exists(r["path"])
    try:
        r["size_mb"] = f"{r['file_size']/1024/1024:.1f}MB" if r.get("file_size") else "?"
    except Exception:
        r["size_mb"] = "?"
    if r.get("duration_min"):
        mins = int(r["duration_min"])
        secs = int((r["duration_min"] - mins) * 60)
        r["duration_str"] = f"{mins}:{secs:02d}"
    else:
        r["duration_str"] = "?"
    thumb = r.get("thumb", "")
    r["thumb_url"] = f"/thumb/{r['id']}" if (thumb and os.path.exists(thumb)) else ""
    r["ext"] = os.path.splitext(r["path"])[1].lower()
    r["is_video"] = r["ext"] in VIDEO_MIME
    r["is_image"] = r["ext"] in IMAGE_MIME
    r["hash"] = r.get("md5", "")
    r["is_fav"] = (r["hash"] in fav_hashes) if fav_hashes is not None else _is_fav(r["hash"])
    return r


def _get_tag_info() -> dict:
    """返回模板所需全部标签数据 + 随机推荐。

    单 session 完成所有查询，避免反复开/关 session 的开销。
    """
    import random
    all_tags = tag_list()
    tag_map = {t["name"]: t for t in all_tags}
    favs = _all_favs()

    used = [t for t in all_tags if t.get("count", 0) > 0
            and t["name"] not in ("无感", "不喜欢", "垃圾")]
    random.shuffle(used)

    recs = []
    count_all = 0

    with get_session("video") as session:
        count_all = session.exec(select(func.count()).select_from(Video)).one()

        for t in used[:8]:
            if len(recs) >= 3:
                break
            try:
                stmt = (
                    select(Video)
                    .join(VideoTagLink, Video.md5 == VideoTagLink.video_md5)
                    .join(VideoTag, VideoTag.id == VideoTagLink.tag_id)
                    .where(VideoTag.name == t["name"])
                    .order_by(func.random())
                    .limit(8)
                )
                rows = session.exec(stmt).all()
                if not rows:
                    continue
                # 预加载标签，避免后续 lazy load
                for v in rows:
                    _ = v.tags if v.tags is not None else []
                recs.append({
                    "tag": t,
                    "videos": [_enrich_media(v.to_dict(), favs) for v in rows],
                })
            except Exception:
                pass

    return {"all_tags": all_tags, "tag_map": tag_map,
            "count_all": count_all, "recs": recs}


# ═══════════════════════════════════════════════════════════════
# 首页
# ═══════════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    with get_session("video") as session:
        video_count = session.exec(select(func.count()).select_from(Video)).one()
        recent_rows = session.exec(
            select(Video.id, Video.path, Video.thumb, Video.duration_min)
            .order_by(Video.id.desc()).limit(8)
        ).all()
    recent_videos = []
    for r in recent_rows:
        has_thumb = bool(r[2] and os.path.exists(r[2]))
        fname = os.path.basename(r[1]) if r[1] else ""
        d = r[3] or 0
        dur_str = f"{int(d)}分{int((d%1)*60)}秒" if d > 0 else ""
        recent_videos.append({
            "id": r[0], "filename": fname, "has_thumb": has_thumb, "duration_str": dur_str,
        })

    image_count = 0
    recent_albums = []
    try:
        with get_session("image") as session:
            image_count = session.exec(select(func.count()).select_from(Album)).one()
            rows = session.exec(
                select(Album.id, Album.name, Album.cover, Album.cover_image_id, Album.image_count)
                .order_by(Album.id.desc()).limit(6)
            ).all()
            recent_albums = [{
                "id": r[0], "name": r[1],
                "has_cover": bool(
                    r[3] or (r[2] and os.path.exists(r[2]))
                ),
                "image_count": r[4],
            } for r in rows]
    except Exception:
        pass

    return templates.TemplateResponse(request, "home.html", {
        "request": request,
        "video_count": video_count, "image_count": image_count,
        "recent_videos": recent_videos, "recent_albums": recent_albums,
        "lib_path": library.current()["path"],
        "has_login": bool(_server_password),
        **_theme_vars,
    })


@app.get("/api/home")
async def api_home(request: Request):
    """首页数据 — JSON"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    with get_session("video") as session:
        video_count = session.exec(select(func.count()).select_from(Video)).one()
        recent_rows = session.exec(
            select(Video.id, Video.path, Video.thumb, Video.duration_min, Video.md5)
            .order_by(Video.id.desc()).limit(8)
        ).all()
    favs = _all_favs()
    recent_videos = []
    for r in recent_rows:
        has_thumb = bool(r[2] and os.path.exists(r[2]))
        fname = os.path.basename(r[1]) if r[1] else ""
        d = r[3] or 0
        recent_videos.append({
            "id": r[0], "filename": fname, "has_thumb": has_thumb,
            "duration_str": f"{int(d)}分{int((d%1)*60)}秒" if d > 0 else "",
            "thumb_url": f"/thumb/{r[0]}" if has_thumb else "",
            "is_fav": r[4] in favs if r[4] else False,
        })

    image_count = 0
    recent_albums = []
    try:
        with get_session("image") as session:
            image_count = session.exec(select(func.count()).select_from(Album)).one()
            rows = session.exec(
                select(Album.id, Album.name, Album.cover, Album.cover_image_id,
                       Album.image_count, Album.fingerprint)
                .order_by(Album.id.desc()).limit(6)
            ).all()
            recent_albums = [{
                "id": r[0], "name": r[1],
                "has_cover": bool(r[3] or (r[2] and os.path.exists(r[2]))),
                "image_count": r[4],
                "thumb_url": f"/album_thumb/{r[0]}",
                "is_fav": r[5] in favs if r[5] else False,
            } for r in rows]
    except Exception:
        pass

    return {
        "video_count": video_count, "image_count": image_count,
        "recent_videos": recent_videos, "recent_albums": recent_albums,
        "lib_path": library.current()["path"],
    }


# ═══════════════════════════════════════════════════════════════
# 系列
# ═══════════════════════════════════════════════════════════════

@app.get("/series", response_class=HTMLResponse)
async def series_redirect(request: Request):
    return RedirectResponse("/video/series", status_code=302)


@app.get("/video/series", response_class=HTMLResponse)
async def video_series_list(request: Request):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_list(request, "video")


@app.get("/image/series", response_class=HTMLResponse)
async def image_series_list(request: Request):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_list(request, "image")


async def _render_series_list(request: Request, item_type: str):
    from components.database.series import list_all_series
    from components.models import VideoSeriesItem, ImageSeriesItem

    all_series = [s for s in list_all_series()
                  if (item_type == "video" and s["video_count"] > 0) or
                     (item_type == "image" and s["image_count"] > 0)]

    enriched = []
    for s in all_series:
        thumbs = []
        if item_type == "video":
            with get_session("video") as session:
                stmt = (
                    select(Video.id)
                    .join(VideoSeriesItem, Video.id == VideoSeriesItem.video_id)
                    .where(VideoSeriesItem.series_name == s["name"])
                    .order_by(VideoSeriesItem.sort_order)
                    .limit(4)
                )
                for vid in session.exec(stmt).all():
                    thumbs.append(f"/thumb/{vid}")
        else:
            with get_session("image") as session:
                stmt = (
                    select(Album.id)
                    .join(ImageSeriesItem, Album.id == ImageSeriesItem.album_id)
                    .where(ImageSeriesItem.series_name == s["name"])
                    .order_by(ImageSeriesItem.sort_order)
                    .limit(4)
                )
                for aid in session.exec(stmt).all():
                    thumbs.append(f"/album_thumb/{aid}")
        enriched.append({**s, "thumbs": thumbs[:4], "item_type": item_type})

    return templates.TemplateResponse(request, "series_list.html", {
        "request": request, "series_list": enriched, "item_type": item_type,
        **_theme_vars,
    })


@app.get("/video/series/{name:path}", response_class=HTMLResponse)
async def video_series_detail(request: Request, name: str):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_detail(request, name, "video")


@app.get("/image/series/{name:path}", response_class=HTMLResponse)
async def image_series_detail(request: Request, name: str):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return await _render_series_detail(request, name, "image")


async def _render_series_detail(request: Request, name: str, item_type: str):
    from components.database.series import get_series_items
    items = [it for it in get_series_items(name) if it.get("item_type") == item_type]
    if not items:
        raise HTTPException(status_code=404, detail=f"系列 '{name}' 无{item_type}内容")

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
        "request": request, "series_name": name, "items": enriched,
        "total": len(enriched), "item_type": item_type,
        **_theme_vars,
    })


@app.get("/api/series")
async def api_series_list(request: Request):
    """系列列表 — JSON"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    from components.database.series import list_all_series
    all_series = list_all_series()
    return {"series": all_series}


@app.get("/api/series/{name:path}")
async def api_series_detail(request: Request, name: str):
    """系列详情 — JSON"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    from components.database.series import get_series_items
    items = get_series_items(name)
    if not items:
        raise HTTPException(status_code=404)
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
    return {"name": name, "items": enriched, "total": len(enriched)}


# ═══════════════════════════════════════════════════════════════
# 图集列表
# ═══════════════════════════════════════════════════════════════

@app.get("/image", response_class=HTMLResponse)
async def albums_page(
    request: Request,
    page: int = Query(1, ge=1),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    tag_names = [t.strip() for t in tags.split(",") if t.strip()] or None
    albums, total = find_albums(page, PAGE_SIZE, search, tag_names, sort)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

    for a in albums:
        a["hash"] = a.get("fingerprint", "")
        a["is_fav"] = _is_fav(a["fingerprint"])
        a["has_cover"] = bool(
            a.get("cover_image_id") or
            (a.get("cover") and os.path.exists(a["cover"]))
        )
        try:
            a["size_mb"] = f"{a['file_size']/1024/1024:.1f}MB" if a.get("file_size") else "?"
        except Exception:
            a["size_mb"] = "?"
        try:
            a["tags_list"] = _user_tags(get_tags_for_album(a.get("fingerprint", "")))
        except Exception:
            a["tags_list"] = []
        a["filename"] = a.get("name", "")
        a["thumb_url"] = f"/album_thumb/{a['id']}"  # 始终有 URL，album_thumb 自带 SVG 兜底

    tag_info = _get_tag_info()

    return templates.TemplateResponse(request, "media_list.html", {
        "request": request, "media_type": "image", "items": albums,
        "total": total, "page": page, "total_pages": total_pages,
        "search": search, "tags": tags, "sort": sort,
        **tag_info, "has_login": bool(_server_password), **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 视频列表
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
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    try:
        return _render_index(request, page, search, tags, "video", sort, mode, fav, dur_min, dur_max)
    except Exception:
        log.error(f"index page error: {traceback.format_exc()}")
        raise


def _render_index(request, page, search, tags, media_type, sort, mode, fav,
                  dur_min="", dur_max=""):
    fav_hashes = _all_favs()

    with get_session("video") as session:
        stmt = select(Video)

        if dur_min:
            stmt = stmt.where(Video.duration_min >= float(dur_min))
        if dur_max:
            stmt = stmt.where(Video.duration_min <= float(dur_max))

        tag_names = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_names:
            for tn in tag_names:
                stmt = stmt.where(Video.tags.any(VideoTag.name == tn))

        if search:
            stmt = stmt.where(Video.path.contains(search))

        # media type filter by extension
        if media_type == "video":
            # all rows in videos table are videos by definition
            pass
        elif media_type == "image":
            stmt = stmt.where(or_(*[Video.path.endswith(ext) for ext in IMAGE_MIME]))

        # favorite filter
        if fav == "1":
            if not fav_hashes:
                return _empty_index_response(request, media_type, search, tags,
                                             sort, mode, fav, dur_min, dur_max)
            # chunk into 900 for SQLite variable limit
            fav_list = list(fav_hashes)
            if len(fav_list) <= 900:
                stmt = stmt.where(Video.md5.in_(fav_list))
            else:
                conditions = []
                for i in range(0, len(fav_list), 900):
                    chunk = fav_list[i:i+900]
                    conditions.append(Video.md5.in_(chunk))
                stmt = stmt.where(or_(*conditions))

        # total
        total = session.exec(
            select(func.count()).select_from(stmt.subquery())
        ).one()
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

        if page > total_pages:
            page = total_pages

        # sort + paginate
        order = VIDEO_SORT.get(sort, Video.id.desc())
        offset = (page - 1) * PAGE_SIZE
        stmt = stmt.order_by(order).offset(offset).limit(PAGE_SIZE)
        videos = session.exec(stmt).all()

        # load tags
        for v in videos:
            _ = v.tags if v.tags is not None else []

        media_list = [_enrich_media(v.to_dict(), fav_hashes) for v in videos]

    tag_info = _get_tag_info()

    return templates.TemplateResponse(request, "media_list.html", {
        "request": request, "media_type": media_type, "items": media_list,
        "total": total, "page": page, "total_pages": total_pages,
        "search": search, "tags": tags,
        "dur_min": dur_min, "dur_max": dur_max,
        "sort": sort, "mode": mode, "fav": fav,
        **tag_info, "lib_path": library.current()["path"],
        "has_login": bool(_server_password), **_theme_vars,
    })


def _empty_index_response(request, media_type, search, tags, sort, mode, fav,
                          dur_min="", dur_max=""):
    tag_info = _get_tag_info()
    return templates.TemplateResponse(request, "media_list.html", {
        "request": request, "media_type": media_type, "items": [], "total": 0,
        "page": 1, "total_pages": 1, "search": search, "tags": tags,
        "dur_min": "", "dur_max": "", "sort": sort, "mode": mode, "fav": fav,
        **tag_info, "lib_path": library.current()["path"],
        "has_login": bool(_server_password), **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 视频详情
# ═══════════════════════════════════════════════════════════════

@app.get("/video/{vid}", response_class=HTMLResponse)
async def video_page(
    request: Request, vid: str,
    sort: str = Query("newest"), tags: str = Query(""),
    search: str = Query(""), dur_min: str = Query(""),
    dur_max: str = Query(""), fav: str = Query(""),
    series: str = Query(""),
):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)

    r = _get_media(vid)
    if not r:
        return templates.TemplateResponse(request, "404.html", {"request": request}, status_code=404)
    r = _enrich_media(r)

    prev_vid = ""
    next_vid = ""
    pos_info = None
    playlist = []
    series_name = series

    if series:
        from components.models import VideoSeriesItem
        with get_session("video") as session:
            stmt = (
                select(Video.id, Video.path)
                .join(VideoSeriesItem, Video.id == VideoSeriesItem.video_id)
                .where(VideoSeriesItem.series_name == series)
                .order_by(VideoSeriesItem.sort_order, Video.id)
            )
            srows = session.exec(stmt).all()
        all_ids = [r2[0] for r2 in srows]
        playlist = [{"id": r2[0], "filename": os.path.basename(r2[1])} for r2 in srows]
        total = len(all_ids)
        for i, vid_id in enumerate(all_ids):
            if vid_id == vid:
                prev_vid = all_ids[i - 1] if i > 0 else ""
                next_vid = all_ids[i + 1] if i + 1 < total else ""
                pos_info = {"pos": i + 1, "total": total,
                            "has_prev": i > 0, "has_next": i + 1 < total}
                break
    else:
        # filter-based playlist
        with get_session("video") as session:
            stmt = select(Video.id, Video.path)
            tag_names = [t.strip() for t in tags.split(",") if t.strip()]
            if tag_names:
                for tn in tag_names:
                    stmt = stmt.where(Video.tags.any(VideoTag.name == tn))
            if search:
                stmt = stmt.where(Video.path.contains(search))
            if dur_min:
                stmt = stmt.where(Video.duration_min >= float(dur_min))
            if dur_max:
                stmt = stmt.where(Video.duration_min <= float(dur_max))
            if fav == "1":
                fav_hashes = _all_favs()
                if fav_hashes:
                    stmt = stmt.where(Video.md5.in_(list(fav_hashes)))
            order = VIDEO_SORT.get(sort, Video.id.desc())
            all_rows = session.exec(stmt.order_by(order)).all()

        all_ids = [r2[0] for r2 in all_rows]
        playlist = [{"id": r2[0], "filename": os.path.basename(r2[1])} for r2 in all_rows]
        total = len(all_ids)
        for i, vid_id in enumerate(all_ids):
            if vid_id == vid:
                prev_vid = all_ids[i - 1] if i > 0 else ""
                next_vid = all_ids[i + 1] if i + 1 < total else ""
                pos_info = {"pos": i + 1, "total": total,
                            "has_prev": i > 0, "has_next": i + 1 < total}
                break

    # random fallback for next
    if not next_vid:
        with get_session("video") as session:
            fb = session.exec(
                select(Video.id).where(Video.id != vid).order_by(func.random()).limit(1)
            ).first()
            if fb:
                next_vid = fb

    # related recommendations
    import random as _random
    video_tags = r.get("tags_list", [])
    cat_recs = {}
    _random.shuffle(video_tags)
    rec_tags = video_tags[:3]
    if len(rec_tags) < 3:
        all_t = [t for t in tag_list() if t.get("count", 0) > 0 and t["name"] not in rec_tags]
        _random.shuffle(all_t)
        rec_tags += [t["name"] for t in all_t[:3 - len(rec_tags)]]

    for tag_name in rec_tags:
        try:
            with get_session("video") as session:
                stmt = (
                    select(Video)
                    .join(VideoTagLink, Video.md5 == VideoTagLink.video_md5)
                    .join(VideoTag, VideoTag.id == VideoTagLink.tag_id)
                    .where(VideoTag.name == tag_name, Video.id != vid)
                    .order_by(func.random()).limit(8)
                )
                rows = session.exec(stmt).all()
                if rows:
                    for v in rows:
                        _ = v.tags if v.tags is not None else []
                    cat_recs[tag_name] = [_enrich_media(v.to_dict()) for v in rows]
        except Exception:
            pass

    return templates.TemplateResponse(request, "detail.html", {
        "request": request, "media": r,
        "prev_vid": prev_vid, "next_vid": next_vid,
        "pos_info": pos_info, "playlist": playlist,
        "cat_recs": cat_recs,
        "sort": sort, "tags": tags, "search": search,
        "dur_min": dur_min, "dur_max": dur_max, "fav": fav,
        "series_name": series_name,
        **_get_tag_info(), **_theme_vars,
    })


@app.get("/image_file/{vid}", response_class=HTMLResponse)
async def image_page(request: Request, vid: str):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    r = _get_media(vid)
    if not r:
        return templates.TemplateResponse(request, "404.html",
                                          {"request": request, **_theme_vars}, status_code=404)
    r = _enrich_media(r)
    if not r["file_exists"]:
        return templates.TemplateResponse(request, "detail.html", {
            "request": request, "media": r, **_get_tag_info(), **_theme_vars,
        })
    return templates.TemplateResponse(request, "image_detail.html", {
        "request": request, "media": r, **_get_tag_info(), **_theme_vars,
    })


# ═══════════════════════════════════════════════════════════════
# 文件传输辅助 — Nginx X-Accel / 直出
# ═══════════════════════════════════════════════════════════════

_BEHIND_NGINX = True


def _serve_file(path: str, media_type: str = "application/octet-stream",
                filename: str = None):
    """返回文件：Nginx X-Accel-Redirect 优先，否则 FileResponse。"""
    if not os.path.exists(path):
        raise HTTPException(status_code=404)

    if _BEHIND_NGINX:
        from urllib.parse import quote
        npath = quote(path.replace("\\", "/"), safe="/:")
        resp = Response(status_code=200, media_type=media_type)
        resp.headers["X-Accel-Redirect"] = f"/protected/{npath}"
        if filename:
            resp.headers["Content-Disposition"] = (
                f'inline; filename="{filename}"')
        return resp
    return FileResponse(path, media_type=media_type, filename=filename)


def _guess_mime(fp: str) -> str:
    ext = os.path.splitext(fp)[1].lower()
    return VIDEO_MIME.get(ext) or IMAGE_MIME.get(ext) or "application/octet-stream"


@app.get("/stream/{vid}")
async def stream_video(vid: str, request: Request):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        _slog(f"[stream] 404 vid={vid}")
        raise HTTPException(status_code=404)
    src = r["path"]
    fname = os.path.basename(src)
    fsize_mb = (os.path.getsize(src) or 0) / (1024 * 1024)
    ext = os.path.splitext(src)[1].lower()
    vc = r.get("vcodec", "") or ""
    ac = r.get("acodec", "") or ""

    _slog(f"[stream] vid={vid} file={fname[:60]} ext={ext} size={int(fsize_mb)}MB "
          f"vcodec={vc} acodec={ac}")

    # iOS → HLS 自适应流（解决 Safari 缓冲断流）
    ua = request.headers.get("User-Agent", "")
    if "iPhone" in ua or "iPad" in ua:
        from components.transcode import cache_path
        hls_dir = cache_path(vid).replace(".mp4", "_hls")
        playlist = os.path.join(hls_dir, "playlist.m3u8")
        if os.path.exists(playlist):
            _slog(f"[stream] iOS HLS vid={vid}")
            return _serve_file(playlist, "application/vnd.apple.mpegurl")
        # 后台生成 HLS: -c copy 不重编码，72x 速度
        import subprocess, threading
        cached = r.get("cache_path") or cache_path(vid)
        if os.path.exists(cached):
            def _gen_hls():
                os.makedirs(hls_dir, exist_ok=True)
                subprocess.run(["ffmpeg", "-y", "-i", cached, "-c", "copy",
                    "-hls_time", "6", "-hls_list_size", "0",
                    "-hls_segment_filename", os.path.join(hls_dir, "seg_%03d.ts"),
                    "-hls_base_url", f"/hls/{vid}/",
                    playlist], capture_output=True, timeout=300)
            threading.Thread(target=_gen_hls, daemon=True).start()
            _slog(f"[stream] iOS HLS生成中，先返MP4 vid={vid}")
            return _serve_file(cached, "video/mp4")
        # 没缓存 → 走转码
        return RedirectResponse(f"/stream_transcode/{vid}", status_code=302)

    cached = r.get("cache_path", "") or ""
    if cached and os.path.exists(cached) and os.path.getsize(cached) > 0:
        _slog(f"[stream] 缓存命中 vid={vid} (DB)")
        return _serve_file(cached, "video/mp4")
    from components.transcode import cache_path
    cached = cache_path(vid)
    if os.path.exists(cached) and os.path.getsize(cached) > 0:
        _slog(f"[stream] 缓存命中 vid={vid} (计算)")
        return _serve_file(cached, "video/mp4")

    # 智能路由：有编码数据直接用，无数据才 probe
    from components.transcode import is_browser_compatible
    if vc and ac:
        from components.transcode import _probe_format
        fmt = _probe_format(src)
        ok = is_browser_compatible(vc, ac, ext, fmt)
        _slog(f"[stream] DB vc='{vc}' ac='{ac}' ext='{ext}' fmt='{fmt}' → {'OK' if ok else 'TRANSCODE'}")
    else:
        from components.transcode import probe as _probe
        info = _probe(src)
        if info:
            ok = is_browser_compatible(
                info.get("vcodec", ""), info.get("acodec", ""), ext,
                info.get("format_name", ""),
            )
            _slog(f"[stream] probe vc='{info.get('vcodec','')}' ac='{info.get('acodec','')}' ext='{ext}' → {'OK' if ok else 'TRANSCODE'}")
        else:
            ok = False
            _slog(f"[stream] probe FAILED → TRANSCODE")

    if ok:
        return _serve_file(src, _guess_mime(src))
    else:
        _slog(f"[stream] redirect to transcode: {vc}+{ac}")
        return RedirectResponse(f"/stream_transcode/{vid}", status_code=302)


@app.get("/hls/{vid}/{file}")
async def hls_segment(vid: str, file: str):
    """HLS 分片 — nginx X-Accel sendfile 直出。"""
    from components.transcode import cache_path
    hls_dir = cache_path(vid).replace(".mp4", "_hls")
    fp = os.path.join(hls_dir, file)
    if not os.path.exists(fp):
        raise HTTPException(status_code=404)
    return _serve_file(fp, "video/mp2t" if file.endswith(".ts") else "application/vnd.apple.mpegurl")


@app.get("/stream_transcode/{vid}")
async def stream_transcode(vid: str, request: Request):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)

    from components.transcode import cache_path
    dst = cache_path(vid)

    # 缓存命中 → 直接返回
    if os.path.exists(dst):
        _slog(f"[transcode] cache hit vid={vid}")
        return _serve_file(dst, "video/mp4")

    src = r["path"]
    fsize = os.path.getsize(src)
    _slog(f"[transcode] start bg vid={vid} size={fsize//1024//1024}MB")

    # 后台异步转码，不阻塞播放
    import subprocess, threading

    def _bg_transcode():
        try:
            import ffmpeg as _ffmpeg
            tmp = dst + ".tmp"
            (
                _ffmpeg.input(src)
                .output(tmp,
                        vcodec="libx264", preset="ultrafast", crf=23,
                        acodec="aac", audio_bitrate="128k",
                        movflags="+faststart",
                        threads=2)
                .overwrite_output()
                .run(quiet=True)
            )
            if os.path.exists(tmp):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(tmp, dst)
                _slog(f"[transcode] done vid={vid} {os.path.getsize(dst)//1024//1024}MB")
        except Exception as e:
            _slog(f"[transcode] FAIL vid={vid}: {e}")

    threading.Thread(target=_bg_transcode, daemon=True).start()

    # 转码完成前先用原文件（浏览器可能播不了，但至少不白等）
    return FileResponse(src, media_type=_guess_mime(src))


@app.post("/api/client_log")
async def client_log(request: Request):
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
    try:
        msg = request.query_params.get("msg", "")
        ua = request.headers.get("user-agent", "")[:80]
        _slog(f"[client-GET] {msg} | {ua}")
    except Exception as e:
        _slog(f"[client-GET] error: {e}")
    return {"ok": True}


@app.get("/hls_mse_test", response_class=HTMLResponse)
async def hls_mse_test(request: Request):
    return templates.TemplateResponse(request, "hls_mse_test.html", {
        "request": request, **_theme_vars,
    })


@app.get("/hls_seg/{path:path}")
async def hls_segment(path: str):
    fp = os.path.join(library.DATA_DIR, "db1", "hls_mse", path)
    if not os.path.exists(fp):
        raise HTTPException(status_code=404)
    return _serve_file(fp, "application/octet-stream")


# ── 在线设备 ──
_devices: dict[str, float] = {}


@app.get("/api/ping")
async def ping():
    return {"t": _time.time()}


@app.post("/api/heartbeat")
async def heartbeat_post(request: Request):
    ip = request.client.host if request.client else "?"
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
        rtt = round((now - body.get("t", now)) * 1000)
    except Exception:
        rtt = 0
    name = ip
    if "iPad" in ua: name = "iPad"
    elif "iPhone" in ua: name = "iPhone"
    elif "Android" in ua: name = "Android"
    elif "Windows" in ua: name = "Windows"
    _devices[ip] = {"last_seen": now, "name": name, "ua": ua, "rtt": rtt}
    for k in list(_devices):
        if now - _devices[k]["last_seen"] > 300:
            del _devices[k]
    return {"ok": True, "rtt_ms": rtt}


@app.get("/api/devices")
async def list_devices():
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
    """iOS 专用流 — 必须走缓存/转码，原片缺 faststart 无法缓冲。"""
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)

    # 优先缓存
    cached = r.get("cache_path", "") or ""
    if cached and os.path.exists(cached) and os.path.getsize(cached) > 0:
        _slog(f"[ios] cache hit vid={vid}")
        return _serve_file(cached, "video/mp4")

    from components.transcode import cache_path
    cached = cache_path(vid)
    if os.path.exists(cached) and os.path.getsize(cached) > 0:
        _slog(f"[ios] cache hit (calc) vid={vid}")
        return _serve_file(cached, "video/mp4")

    # 无缓存 → 强制转码
    _slog(f"[ios] 无缓存，转码 vid={vid}")
    return RedirectResponse(f"/stream_transcode/{vid}", status_code=302)


@app.get("/raw/{vid}")
async def raw_file(vid: str):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    return _serve_file(r["path"], _guess_mime(r["path"]),
                       filename=os.path.basename(r["path"]))


@app.get("/thumb/{vid}")
async def thumb(vid: str):
    r = _get_media(vid)
    if r and r.get("thumb") and os.path.exists(r["thumb"]):
        return _serve_file(r["thumb"], "image/jpeg")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" '
        'viewBox="0 0 320 180"><rect fill="#0d1220" width="320" height="180"/>'
        '<text fill="#667788" x="160" y="95" text-anchor="middle" '
        'font-size="40">\U0001f3ac</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


# ═══════════════════════════════════════════════════════════════
# 图集辅助 — 查 ImageFile
# ═══════════════════════════════════════════════════════════════

def _get_album_images(aid: str) -> dict | None:
    """获取图集数据 + image_file 列表 + 下一个图集 ID。"""
    from components.database.image import get_album_images as _gai
    album = get_album(aid)
    if not album:
        return None
    album["hash"] = album.get("fingerprint", "")
    album["is_fav"] = _is_fav(album["hash"])

    # 查 image_file 表
    img_rows = _gai(aid)
    if img_rows:
        album["_images"] = [
            os.path.join(album["path"], r["filename"]) for r in img_rows
        ]
    else:
        # 旧数据 fallback: 直接 glob 文件夹
        import glob as _glob
        imgs = []
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif"):
            imgs.extend(sorted(_glob.glob(os.path.join(album["path"], ext))))
        album["_images"] = imgs

    # 下一个图集
    next_aid = ""
    with get_session("image") as session:
        nxt = session.exec(
            select(Album.id).where(Album.id > aid).order_by(Album.id).limit(1)
        ).first()
        if nxt:
            next_aid = nxt
    album["_next_aid"] = next_aid
    return album


# ═══════════════════════════════════════════════════════════════
# 图集浏览
# ═══════════════════════════════════════════════════════════════

@app.get("/image/{aid}/gallery", response_class=HTMLResponse)
async def album_gallery(request: Request, aid: str, tags: str = Query("")):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    try:
        album = _get_album_images(aid)
        if not album:
            return templates.TemplateResponse(request, "404.html",
                {"request": request, **_theme_vars}, status_code=404)
        return templates.TemplateResponse(request, "album_gallery.html", {
            "request": request, "album": album,
            "images": album["_images"],
            "tags": tags, "next_aid": album["_next_aid"],
            **_theme_vars,
        })
    except Exception:
        log.error(f"album_gallery: {traceback.format_exc()}")
        raise


@app.get("/image/{aid}", response_class=HTMLResponse)
async def album_detail(request: Request, aid: str, tags: str = Query("")):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    try:
        album = _get_album_images(aid)
        if not album:
            return templates.TemplateResponse(request, "404.html",
                {"request": request, **_theme_vars}, status_code=404)

        try:
            album["tags_list"] = _user_tags(get_tags_for_album(album.get("fingerprint", "")))
        except Exception:
            album["tags_list"] = []

        # recommendations
        cat_recs = {}
        for tag_name in album.get("tags_list", [])[:3]:
            try:
                with get_session("image") as session:
                    stmt = (
                        select(Album)
                        .join(AlbumTagLink, Album.fingerprint == AlbumTagLink.album_fingerprint)
                        .join(ImageTag, ImageTag.id == AlbumTagLink.tag_id)
                        .where(ImageTag.name == tag_name, Album.id != aid)
                        .order_by(func.random()).limit(8)
                    )
                    rows = session.exec(stmt).all()
                    if rows:
                        cat_recs[tag_name] = [a.to_dict() for a in rows]
            except Exception:
                pass

        return templates.TemplateResponse(request, "album_detail.html", {
            "request": request, "album": album,
            "images": album["_images"],
            "tags": tags, "next_aid": album["_next_aid"],
            "cat_recs": cat_recs,
            **_get_tag_info(), **_theme_vars,
        })
    except Exception:
        log.error(f"album_detail: {traceback.format_exc()}")
        raise


@app.get("/api/next_album")
async def api_next_album(after: str = Query(""), tags: str = Query("")):
    try:
        with get_session("image") as session:
            stmt = select(Album).where(Album.id > after)
            tag_names = [t.strip() for t in tags.split(",") if t.strip()]
            if tag_names:
                for tn in tag_names:
                    stmt = stmt.where(Album.tags.any(ImageTag.name == tn))
            album = session.exec(stmt.order_by(Album.id).limit(1)).first()
            if not album:
                return {"aid": "", "name": "", "image_count": 0, "images": []}
            from components.database.image import get_album_images as _gai
            imgs = _gai(album.id)
            if imgs:
                images = [f"/album_img/{album.id}/{r['sort_order']}" for r in imgs]
            else:
                images = [f"/album_img/{album.id}/{i}" for i in range(album.image_count)]
            return {
                "aid": album.id, "name": album.name,
                "image_count": album.image_count,
                "images": images,
            }
    except Exception:
        return {"aid": "", "name": "", "image_count": 0, "images": []}


@app.get("/album_img/{aid}/{idx}")
async def album_img(aid: str, idx: int, full: str = Query("")):
    try:
        from components.database.image import get_album_images as _gai
        with get_session("image") as session:
            album = session.get(Album, aid)
            if not album:
                raise HTTPException(status_code=404)

        # 优先查 image_file
        imgs = _gai(aid)
        if imgs and 0 <= idx < len(imgs):
            r = imgs[idx]
            fp = os.path.join(album.path, r["filename"])
            if full == "thumb" and r.get("thumb_path"):
                fp = r["thumb_path"]
            elif full == "thumb":
                fp = r.get("thumb_path", "") or fp
        else:
            # fallback: glob 文件夹
            import glob as _glob
            images = []
            for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif"):
                images.extend(sorted(_glob.glob(os.path.join(album.path, ext))))
            if not (0 <= idx < len(images)):
                raise HTTPException(status_code=404)
            fp = images[idx]
            if full == "thumb":
                thumb_dir = os.path.join(album.path, ".thumbs")
                thumb_name = os.path.splitext(os.path.basename(fp))[0] + ".jpg"
                thumb_fp = os.path.join(thumb_dir, thumb_name)
                if os.path.exists(thumb_fp):
                    fp = thumb_fp

        if os.path.exists(fp):
            ext = os.path.splitext(fp)[1].lower()
            mime = IMAGE_MIME.get(ext, "image/jpeg")
            return _serve_file(fp, mime)
    except HTTPException:
        raise
    except Exception:
        pass
    raise HTTPException(status_code=404)


@app.get("/album_thumb/{aid}")
async def album_thumb(aid: str):
    try:
        with get_session("image") as session:
            album = session.get(Album, aid)
            if not album:
                raise HTTPException(status_code=404)
            # 优先 cover_image_id → ImageFile.thumb_path
            if album.cover_image_id:
                from components.models import ImageFile as _IF
                img = session.get(_IF, album.cover_image_id)
                if img and img.thumb_path and os.path.exists(img.thumb_path):
                    return _serve_file(img.thumb_path, "image/webp")
            # fallback: 旧 cover 路径
            if album.cover and os.path.exists(album.cover):
                ext = os.path.splitext(album.cover)[1].lower()
                mime = IMAGE_MIME.get(ext, "image/jpeg")
                return _serve_file(album.cover, mime)
    except Exception:
        pass
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" '
        'viewBox="0 0 320 180"><rect fill="#0d1220" width="320" height="180"/>'
        '<text fill="#667788" x="160" y="95" text-anchor="middle" '
        'font-size="40">\U0001f5bc</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/download/{vid}")
async def download_file(vid: str):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    return _serve_file(r["path"], "application/octet-stream",
                       filename=os.path.basename(r["path"]))


# ═══════════════════════════════════════════════════════════════
# REST API
# ═══════════════════════════════════════════════════════════════

@app.get("/api/media")
async def api_list(
    page: int = Query(1, ge=1),
    limit: int = Query(50, le=200),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
):
    tag_list_parsed = [t.strip() for t in tags.split(",") if t.strip()] or None
    items, total = find(page, limit, search, tag_list_parsed, sort)
    return {
        "total": total, "page": page, "limit": limit,
        "items": [_enrich_media(r) for r in items],
    }


@app.get("/api/media/{vid}")
async def api_detail(vid: str, sort: str = Query("newest"),
                     tags: str = Query(""), search: str = Query(""),
                     dur_min: str = Query(""), dur_max: str = Query(""),
                     fav: str = Query("")):
    r = get_one(vid)
    if not r:
        raise HTTPException(status_code=404)
    r = _enrich_media(dict(r))

    try:
        with get_session("video") as session:
            stmt = select(Video.id)
            tag_names = [t.strip() for t in tags.split(",") if t.strip()]
            if tag_names:
                for tn in tag_names:
                    stmt = stmt.where(Video.tags.any(VideoTag.name == tn))
            if search:
                stmt = stmt.where(Video.path.contains(search))
            if dur_min:
                stmt = stmt.where(Video.duration_min >= float(dur_min))
            if dur_max:
                stmt = stmt.where(Video.duration_min <= float(dur_max))
            if fav == "1":
                fav_hashes = _all_favs()
                if fav_hashes:
                    stmt = stmt.where(Video.md5.in_(list(fav_hashes)))
            order = VIDEO_SORT.get(sort, Video.id.desc())
            ids = session.exec(stmt.order_by(order)).all()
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
    try:
        body = await request.json()
        tag_names = body.get("tags", [])
        r = get_one(vid)
        if not r:
            return {"ok": False, "error": "视频不存在"}
        set_tags_for_video(r["md5"], tag_names)
        return {"ok": True}
    except Exception as e:
        log.error("retag failed: %s", e)
        return {"ok": False, "error": str(e)}


@app.post("/api/album/{aid}/retag")
async def api_album_retag(aid: str, request: Request):
    try:
        body = await request.json()
        tag_names = body.get("tags", [])
        a = get_album(aid)
        if not a:
            return {"ok": False, "error": "图集不存在"}
        set_tags_for_album(a["fingerprint"], tag_names)
        return {"ok": True}
    except Exception as e:
        log.error("album retag failed: %s", e)
        return {"ok": False, "error": str(e)}


@app.post("/api/favorite/{hash_val}")
async def api_favorite(hash_val: str):
    try:
        is_fav = _toggle_fav(hash_val)
        return {"ok": True, "favorite": is_fav}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ═══════════════════════════════════════════════════════════════
# Vue SPA API — 视频列表/详情
# ═══════════════════════════════════════════════════════════════

@app.get("/api/videos")
async def api_videos(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(50, le=200),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
    fav: str = Query(""),
    dur_min: str = Query(""),
    dur_max: str = Query(""),
):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    fav_hashes = _all_favs()

    with get_session("video") as session:
        stmt = select(Video)

        if dur_min:
            stmt = stmt.where(Video.duration_min >= float(dur_min))
        if dur_max:
            stmt = stmt.where(Video.duration_min <= float(dur_max))

        tag_names = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_names:
            for tn in tag_names:
                stmt = stmt.where(Video.tags.any(VideoTag.name == tn))

        if search:
            stmt = stmt.where(Video.path.contains(search))

        if fav == "1":
            if not fav_hashes:
                return {"total": 0, "page": page, "page_size": limit, "items": []}
            fav_list = list(fav_hashes)
            if len(fav_list) <= 900:
                stmt = stmt.where(Video.md5.in_(fav_list))
            else:
                conditions = []
                for i in range(0, len(fav_list), 900):
                    chunk = fav_list[i:i+900]
                    conditions.append(Video.md5.in_(chunk))
                stmt = stmt.where(or_(*conditions))

        total = session.exec(
            select(func.count()).select_from(stmt.subquery())
        ).one()
        total_pages = max(1, (total + limit - 1) // limit)

        if page > total_pages:
            page = total_pages

        order = VIDEO_SORT.get(sort, Video.id.desc())
        offset = (page - 1) * limit
        stmt = stmt.order_by(order).offset(offset).limit(limit)
        videos = session.exec(stmt).all()

        for v in videos:
            _ = v.tags if v.tags is not None else []

        items = [_enrich_media(v.to_dict(), fav_hashes) for v in videos]

    return {"total": total, "page": page, "page_size": limit, "items": items}


@app.get("/api/video/{vid}")
async def api_video_detail(
    request: Request, vid: str,
    sort: str = Query("newest"), tags: str = Query(""),
    search: str = Query(""), dur_min: str = Query(""),
    dur_max: str = Query(""), fav: str = Query(""),
    series: str = Query(""),
):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    r = _get_media(vid)
    if not r:
        raise HTTPException(status_code=404)
    r = _enrich_media(r)

    prev_vid = ""
    next_vid = ""
    pos_info = None
    playlist = []

    if series:
        from components.models import VideoSeriesItem
        with get_session("video") as session:
            stmt = (
                select(Video.id, Video.path)
                .join(VideoSeriesItem, Video.id == VideoSeriesItem.video_id)
                .where(VideoSeriesItem.series_name == series)
                .order_by(VideoSeriesItem.sort_order, Video.id)
            )
            srows = session.exec(stmt).all()
        all_ids = [r2[0] for r2 in srows]
        playlist = [{"id": r2[0], "filename": os.path.basename(r2[1])} for r2 in srows]
        total = len(all_ids)
        for i, vid_id in enumerate(all_ids):
            if vid_id == vid:
                prev_vid = all_ids[i - 1] if i > 0 else ""
                next_vid = all_ids[i + 1] if i + 1 < total else ""
                pos_info = {"pos": i + 1, "total": total,
                            "has_prev": i > 0, "has_next": i + 1 < total}
                break
    else:
        with get_session("video") as session:
            stmt = select(Video.id, Video.path)
            tag_names = [t.strip() for t in tags.split(",") if t.strip()]
            if tag_names:
                for tn in tag_names:
                    stmt = stmt.where(Video.tags.any(VideoTag.name == tn))
            if search:
                stmt = stmt.where(Video.path.contains(search))
            if dur_min:
                stmt = stmt.where(Video.duration_min >= float(dur_min))
            if dur_max:
                stmt = stmt.where(Video.duration_min <= float(dur_max))
            if fav == "1":
                fav_hashes = _all_favs()
                if fav_hashes:
                    stmt = stmt.where(Video.md5.in_(list(fav_hashes)))
            order = VIDEO_SORT.get(sort, Video.id.desc())
            all_rows = session.exec(stmt.order_by(order)).all()

        all_ids = [r2[0] for r2 in all_rows]
        playlist = [{"id": r2[0], "filename": os.path.basename(r2[1])} for r2 in all_rows]
        total = len(all_ids)
        for i, vid_id in enumerate(all_ids):
            if vid_id == vid:
                prev_vid = all_ids[i - 1] if i > 0 else ""
                next_vid = all_ids[i + 1] if i + 1 < total else ""
                pos_info = {"pos": i + 1, "total": total,
                            "has_prev": i > 0, "has_next": i + 1 < total}
                break

    if not next_vid:
        with get_session("video") as session:
            fb = session.exec(
                select(Video.id).where(Video.id != vid).order_by(func.random()).limit(1)
            ).first()
            if fb:
                next_vid = fb

    # 推荐
    import random as _random
    video_tags = r.get("tags_list", [])
    cat_recs = {}
    _random.shuffle(video_tags)
    rec_tags = video_tags[:3]
    if len(rec_tags) < 3:
        all_t = [t for t in tag_list() if t.get("count", 0) > 0 and t["name"] not in rec_tags]
        _random.shuffle(all_t)
        rec_tags += [t["name"] for t in all_t[:3 - len(rec_tags)]]

    for tag_name in rec_tags:
        try:
            with get_session("video") as session:
                stmt = (
                    select(Video)
                    .join(VideoTagLink, Video.md5 == VideoTagLink.video_md5)
                    .join(VideoTag, VideoTag.id == VideoTagLink.tag_id)
                    .where(VideoTag.name == tag_name, Video.id != vid)
                    .order_by(func.random()).limit(8)
                )
                rows = session.exec(stmt).all()
                if rows:
                    for v in rows:
                        _ = v.tags if v.tags is not None else []
                    cat_recs[tag_name] = [_enrich_media(v.to_dict()) for v in rows]
        except Exception:
            pass

    return {
        **r, "prev_vid": prev_vid, "next_vid": next_vid,
        "pos_info": pos_info, "playlist": playlist,
        "cat_recs": cat_recs, "series_name": series,
    }


# ═══════════════════════════════════════════════════════════════
# Vue SPA API — 图集列表/详情/图片
# ═══════════════════════════════════════════════════════════════

@app.get("/api/albums")
async def api_albums(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(50, le=200),
    search: str = Query(""),
    tags: str = Query(""),
    sort: str = Query("newest"),
):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    tag_names = [t.strip() for t in tags.split(",") if t.strip()] or None
    albums, total = find_albums(page, limit, search, tag_names, sort)

    for a in albums:
        a["hash"] = a.get("fingerprint", "")
        a["is_fav"] = _is_fav(a["fingerprint"])
        a["has_cover"] = bool(
            a.get("cover_image_id") or
            (a.get("cover") and os.path.exists(a["cover"]))
        )
        try:
            a["size_mb"] = f"{a['file_size']/1024/1024:.1f}MB" if a.get("file_size") else "?"
        except Exception:
            a["size_mb"] = "?"
        try:
            a["tags_list"] = _user_tags(get_tags_for_album(a.get("fingerprint", "")))
        except Exception:
            a["tags_list"] = []
        a["filename"] = a.get("name", "")
        a["thumb_url"] = f"/album_thumb/{a['id']}"

    return {"total": total, "page": page, "page_size": limit, "items": albums}


@app.get("/api/album/{aid}")
async def api_album_detail(request: Request, aid: str):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    album = _get_album_images(aid)
    if not album:
        raise HTTPException(status_code=404)

    try:
        album["tags_list"] = _user_tags(get_tags_for_album(album.get("fingerprint", "")))
    except Exception:
        album["tags_list"] = []

    # recommendations
    cat_recs = {}
    for tag_name in album.get("tags_list", [])[:3]:
        try:
            with get_session("image") as session:
                stmt = (
                    select(Album)
                    .join(AlbumTagLink, Album.fingerprint == AlbumTagLink.album_fingerprint)
                    .join(ImageTag, ImageTag.id == AlbumTagLink.tag_id)
                    .where(ImageTag.name == tag_name, Album.id != aid)
                    .order_by(func.random()).limit(8)
                )
                rows = session.exec(stmt).all()
                if rows:
                    cat_recs[tag_name] = [a.to_dict() for a in rows]
        except Exception:
            pass

    # 生成图片 URL 列表
    from components.database.image import get_album_images as _gai2
    img_urls = []
    img_rows = _gai2(aid)
    if img_rows:
        img_urls = [f"/album_img/{aid}/{r['sort_order']}" for r in img_rows]
    elif album.get("_images"):
        img_urls = [f"/album_img/{aid}/{i}" for i in range(len(album["_images"]))]

    return {
        **album, "cat_recs": cat_recs,
        "images": img_urls,
        "next_aid": album.get("_next_aid", ""),
    }


@app.get("/api/album/{aid}/images")
async def api_album_images(request: Request, aid: str):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    from components.database.image import get_album_images as _gai
    album = get_album(aid)
    if not album:
        raise HTTPException(status_code=404)
    img_rows = _gai(aid)
    images = []
    for r in img_rows:
        idx = r.get("sort_order", 0)
        images.append({
            "id": r["id"], "filename": r["filename"],
            "sort_order": idx,
            "width": r.get("width"), "height": r.get("height"),
            "file_size": r.get("file_size"),
            "thumb_path": r.get("thumb_path", ""),
            "thumb_status": r.get("thumb_status", 0),
            "image_status": r.get("image_status", 0),
            "url": f"/album_img/{aid}/{idx}",
        })
    return {"album_id": aid, "images": images, "total": len(images)}


@app.get("/api/tags/search")
async def api_tags_search(q: str = Query("")):
    try:
        if not q:
            return {"tags": []}
        return {"tags": tag_search(q)}
    except Exception as e:
        return {"tags": [], "error": str(e)}


@app.get("/api/tags")
async def api_tags():
    try:
        return {"tags": tag_list()}
    except Exception as e:
        log.error("tags API: %s", e)
        return {"tags": [], "error": str(e)}


@app.get("/api/stats")
async def api_stats():
    with get_session("video") as session:
        total = session.exec(select(func.count()).select_from(Video)).one()
        stmt = (
            select(VideoTag.name, func.count(func.distinct(VideoTagLink.video_md5)).label("cnt"))
            .join(VideoTagLink, VideoTag.id == VideoTagLink.tag_id)
            .group_by(VideoTag.name)
            .order_by(func.count(func.distinct(VideoTagLink.video_md5)).desc())
        )
        rows = session.exec(stmt).all()
    return {
        "total": total,
        "by_tags": [{"name": name, "count": cnt} for name, cnt in rows],
        "library_path": lib_path,
    }


# ═══════════════════════════════════════════════════════════════
# 异常处理
# ═══════════════════════════════════════════════════════════════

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
    # SPA 路由不回退到 Jinja2 404
    if request.url.path.startswith("/app"):
        _spa_index = os.path.join(BASE, "web-vue", "dist", "index.html")
        if os.path.exists(_spa_index):
            return FileResponse(_spa_index)
    return templates.TemplateResponse(request, "404.html",
                                      {"request": request, **_theme_vars}, status_code=404)


@app.exception_handler(401)
async def unauthorized(request: Request, exc):
    return RedirectResponse("/login", status_code=302)


# ═══════════════════════════════════════════════════════════════
# 启动
# ═══════════════════════════════════════════════════════════════

# Vue3 SPA frontend — 挂载在 /app，与旧 Jinja2 共存
_spa_dir = os.path.join(BASE, "web-vue", "dist")
if os.path.isdir(_spa_dir):
    app.mount("/app", StaticFiles(directory=_spa_dir, html=True), name="frontend")


def main():
    cur = library.current()
    _slog(f"SERVER START library={cur['name']} path={cur['path']} auth={'on' if _server_password else 'off'}")
    log.info("Library: %s (%s)", cur['name'], cur['path'])
    log.info("Auth: %s", 'enabled' if _server_password else 'disabled')
    log.info("Starting at http://0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")


if __name__ == "__main__":
    main()
