"""REST API — SPA + 标签 + 收藏 + 设备 + 统计"""
import os, time as _time, traceback
from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse
from fastapi import HTTPException

from components.database.video import get_one, find, SORT_MAP as VIDEO_SORT
from components.database.image import find_albums, get_album, get_album_images as _gai
from components.database.session import get_session
from components.tagger import (
    tag_list, tag_search,
    set_tags_for_video, get_tags_for_video,
    set_tags_for_album, get_tags_for_album,
)
from sqlmodel import select, func, or_
from components.models import Video, VideoTag, VideoTagLink, Album, ImageTag, AlbumTagLink

from components.server.config import log, _slog, pub
from components.server.auth import _check_auth
from components.server.helpers import (
    _get_media, _enrich_media, _is_fav, _toggle_fav, _all_favs,
    _user_tags, _get_tag_info,
)

router = APIRouter()

# ── 设备心跳 ──
_devices: dict[str, float] = {}


@router.post("/api/client_log")
async def client_log(request: Request):
    try:
        body = await request.json()
        msg = body.get("msg", "")
        ua = request.headers.get("user-agent", "")[:80]
        _slog(f"[client] {msg} | {ua}")
    except Exception as e:
        _slog(f"[client] parse error: {e}")
    return {"ok": True}


@router.get("/api/client_log")
async def client_log_get(request: Request):
    try:
        msg = request.query_params.get("msg", "")
        ua = request.headers.get("user-agent", "")[:80]
        _slog(f"[client-GET] {msg} | {ua}")
    except Exception as e:
        _slog(f"[client-GET] error: {e}")
    return {"ok": True}


@router.post("/api/heartbeat")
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


@router.get("/api/devices")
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


# ── 媒体 API ──
@router.get("/api/media")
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


@router.get("/api/media/{vid}")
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


@router.post("/api/media/{vid}/retag")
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


@router.post("/api/album/{aid}/retag")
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


@router.post("/api/favorite/{hash_val}")
async def api_favorite(hash_val: str):
    try:
        is_fav = _toggle_fav(hash_val)
        return {"ok": True, "favorite": is_fav}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ── 标签 API ──
@router.get("/api/tags/search")
async def api_tags_search(q: str = Query("")):
    try:
        if not q:
            return {"tags": []}
        return {"tags": tag_search(q)}
    except Exception as e:
        return {"tags": [], "error": str(e)}


@router.post("/api/wallpaper")
async def api_wallpaper_save(request: Request):
    """保存壁纸设置到库 prefs.json"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    try:
        body = await request.json()
        from components.config import save_pref
        save_pref("wallpaper_url", body.get("url", ""))
        save_pref("wallpaper_kind", body.get("kind", "") if isinstance(body.get("kind"), str) else "")
        save_pref("wallpaper_fit", body.get("fit", "cover"))
        save_pref("wallpaper_opacity", body.get("opacity", 0.25))
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@router.get("/api/wallpaper")
async def api_wallpaper_load(request: Request):
    """加载壁纸设置"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    from components.config import get_pref
    return {
        "url": get_pref("wallpaper_url", ""),
        "kind": get_pref("wallpaper_kind", ""),
        "fit": get_pref("wallpaper_fit", "cover"),
        "opacity": get_pref("wallpaper_opacity", 0.25),
    }

@router.get("/api/tags")
async def api_tags():
    try:
        return {"tags": tag_list()}
    except Exception as e:
        log.error("tags API: %s", e)
        return {"tags": [], "error": str(e)}

@router.post("/api/tags/color")
async def api_tag_color(request: Request):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    try:
        body = await request.json()
        name = body.get("name", "")
        color = body.get("color", "")
        if not name:
            return JSONResponse({"ok": False, "error": "缺少name"}, status_code=400)
        from components.tagger import tag_get, tag_update
        tag = tag_get(name)
        if not tag:
            return JSONResponse({"ok": False, "error": "标签不存在"}, status_code=404)
        tag_update(tag["id"], color=color)
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/stats")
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
    from components.server.config import _web_theme
    return {
        "total": total,
        "by_tags": [{"name": name, "count": cnt} for name, cnt in rows],
        "library_path": "",
    }


# ── Vue SPA API ──
@router.get("/api/videos")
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


@router.get("/api/video/{vid}")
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
        from components.models import VideoSeriesItem, VideoSeries
        with get_session("video") as session:
            stmt = (
                select(Video.id, Video.path)
                .join(VideoSeriesItem, Video.id == VideoSeriesItem.video_id)
                .join(VideoSeries, VideoSeriesItem.series_id == VideoSeries.id)
                .where(VideoSeries.name == series)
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


@router.get("/api/albums")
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
        a["thumb_url"] = pub(f"/album_thumb/{a['id']}")

    return {"total": total, "page": page, "page_size": limit, "items": albums}


@router.get("/api/album/{aid}")
async def api_album_detail(request: Request, aid: str):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    from components.server.routes_album import _get_album_data
    album = _get_album_data(aid)
    if not album:
        raise HTTPException(status_code=404)

    try:
        album["tags_list"] = _user_tags(get_tags_for_album(album.get("fingerprint", "")))
    except Exception:
        album["tags_list"] = []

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

    img_urls = []
    img_rows = _gai(aid)
    if img_rows:
        img_urls = [pub(f"/album_img/{aid}/{r['sort_order']}") for r in img_rows]
    elif album.get("_images"):
        img_urls = [pub(f"/album_img/{aid}/{i}") for i in range(len(album["_images"]))]

    try:
        from components.database.series import get_item_series
        album["series"] = get_item_series(aid, "image")
    except Exception:
        album["series"] = []

    return {
        **album, "cat_recs": cat_recs,
        "images": img_urls,
        "next_aid": album.get("_next_aid", ""),
    }


@router.get("/api/album/{aid}/images")
async def api_album_images(request: Request, aid: str):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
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
            "url": pub(f"/album_img/{aid}/{idx}"),
        })
    return {"album_id": aid, "images": images, "total": len(images)}


# SPA 登录
@router.post("/api/login")
async def api_login(request: Request):
    import secrets, time
    from components.server.config import _server_password, SESSION_TIMEOUT
    from components.server.auth import _sessions
    try:
        body = await request.json()
        password = body.get("password", "")
    except Exception:
        return JSONResponse({"ok": False, "error": "无效请求"}, status_code=400)
    if password == _server_password:
        token = secrets.token_hex(32)
        _sessions[token] = time.time() + SESSION_TIMEOUT
        resp = JSONResponse({"ok": True})
        resp.set_cookie("mv_token", token, max_age=SESSION_TIMEOUT,
                        httponly=True, samesite="lax")
        return resp
    return JSONResponse({"ok": False, "error": "密码错误"}, status_code=401)
