"""首页路由"""
import os
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from sqlmodel import select, func

from components.database.session import get_session
from components.models import Video, Album
from components import library

from components.server.config import _theme_vars, _server_password, templates, log
from components.server.auth import _check_auth
from components.server.helpers import _all_favs

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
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
                "has_cover": bool(r[3] or (r[2] and os.path.exists(r[2]))),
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


@router.get("/api/home")
async def api_home(request: Request):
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


@router.get("/api/ping")
async def ping():
    import time as _time
    return {"t": _time.time()}
