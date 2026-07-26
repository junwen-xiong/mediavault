"""视频/图集列表 + 详情页 (Jinja2)"""
import os, random as _random, traceback
from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi import HTTPException

from components.database.video import find, get_one, SORT_MAP as VIDEO_SORT
from components.database.image import find_albums, get_album, SORT_MAP as IMAGE_SORT
from components.database.image import get_album_images as _gai
from components.database.session import get_session
from components.tagger import (
    tag_list, tag_search,
    get_tags_for_video, get_tags_for_album,
)
from sqlmodel import select, func, or_
from components.models import Video, VideoTag, VideoTagLink, VideoSeries, VideoSeriesItem, Album, ImageTag, AlbumTagLink

from components.server.config import PAGE_SIZE, IMAGE_MIME, _theme_vars, templates, log
from components.server.auth import _check_auth, _server_password
from components.server.helpers import _get_media, _enrich_media, _is_fav, _user_tags, _get_tag_info, _all_favs
from components import library

router = APIRouter()


# ══════════════════════════════════════════════════
# 图集列表
# ══════════════════════════════════════════════════

@router.get("/image", response_class=HTMLResponse)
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
        a["thumb_url"] = f"/album_thumb/{a['id']}"

    tag_info = _get_tag_info()

    return templates.TemplateResponse(request, "media_list.html", {
        "request": request, "media_type": "image", "items": albums,
        "total": total, "page": page, "total_pages": total_pages,
        "search": search, "tags": tags, "sort": sort,
        **tag_info, "has_login": bool(_server_password), **_theme_vars,
    })


# ══════════════════════════════════════════════════
# 视频列表
# ══════════════════════════════════════════════════

@router.get("/video", response_class=HTMLResponse)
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

        if fav == "1":
            if not fav_hashes:
                return _empty_index_response(request, media_type, search, tags,
                                             sort, mode, fav, dur_min, dur_max)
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
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

        if page > total_pages:
            page = total_pages

        order = VIDEO_SORT.get(sort, Video.id.desc())
        offset = (page - 1) * PAGE_SIZE
        stmt = stmt.order_by(order).offset(offset).limit(PAGE_SIZE)
        videos = session.exec(stmt).all()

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


# ══════════════════════════════════════════════════
# 视频详情
# ══════════════════════════════════════════════════

@router.get("/video/{vid}", response_class=HTMLResponse)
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
