"""系列路由"""
import os
from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi import HTTPException

from components.database.series import list_all_series, get_series_items, add_album_to_series, get_item_series
from components.database.session import get_session
from components.models import Video, VideoSeries, VideoSeriesItem, Album, ImageSeries, ImageSeriesItem
from sqlmodel import select

from components.server.config import _theme_vars, templates, log
from components.server.auth import _check_auth

router = APIRouter()


def _render_series_list(request: Request, item_type: str):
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
                    .join(VideoSeries, VideoSeriesItem.series_id == VideoSeries.id)
                    .where(VideoSeries.name == s["name"])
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
                    .join(ImageSeries, ImageSeriesItem.series_id == ImageSeries.id)
                    .where(ImageSeries.name == s["name"])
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


@router.get("/series", response_class=HTMLResponse)
async def series_redirect(request: Request):
    return RedirectResponse("/video/series", status_code=302)


@router.get("/video/series", response_class=HTMLResponse)
async def video_series_list(request: Request):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return _render_series_list(request, "video")


@router.get("/image/series", response_class=HTMLResponse)
async def image_series_list(request: Request):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return _render_series_list(request, "image")


@router.get("/video/series/{name:path}", response_class=HTMLResponse)
async def video_series_detail(request: Request, name: str):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return _render_series_detail(request, name, "video")


@router.get("/image/series/{name:path}", response_class=HTMLResponse)
async def image_series_detail(request: Request, name: str):
    if not _check_auth(request):
        return RedirectResponse("/login", status_code=302)
    return _render_series_detail(request, name, "image")


def _render_series_detail(request: Request, name: str, item_type: str):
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


@router.get("/api/series")
async def api_series_list(request: Request, type: str = Query("")):
    """列出系列。type=video|image 严格分开，不传则合并。"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    if type == "video":
        from components.database.video import list_series as _ls
        raw = _ls()
    elif type == "image":
        from components.database.image import list_series as _ls
        raw = _ls()
    else:
        raw = list_all_series()

    enriched = []
    for s in raw:
        thumbs = []
        name = s["name"]
        # 仅查询对应数据库的缩略图
        if type != "image" and s.get("video_count", s.get("total", 0) if type == "video" else 0) > 0:
            with get_session("video") as session:
                stmt = (
                    select(Video.id)
                    .join(VideoSeriesItem, Video.id == VideoSeriesItem.video_id)
                    .join(VideoSeries, VideoSeriesItem.series_id == VideoSeries.id)
                    .where(VideoSeries.name == name)
                    .order_by(VideoSeriesItem.sort_order)
                    .limit(4)
                )
                for vid in session.exec(stmt).all():
                    thumbs.append(f"/thumb/{vid}")
        if type != "video" and s.get("image_count", s.get("total", 0) if type == "image" else 0) > 0:
            with get_session("image") as session:
                stmt = (
                    select(Album.id)
                    .join(ImageSeriesItem, Album.id == ImageSeriesItem.album_id)
                    .join(ImageSeries, ImageSeriesItem.series_id == ImageSeries.id)
                    .where(ImageSeries.name == name)
                    .order_by(ImageSeriesItem.sort_order)
                    .limit(4)
                )
                for aid in session.exec(stmt).all():
                    thumbs.append(f"/album_thumb/{aid}")

        item: dict = {"name": name, "thumbs": thumbs[:4]}
        if type:
            item["video_count"] = s.get("video_count", 0)
            item["image_count"] = s.get("image_count", 0)
            item["total"] = s.get("total", 0)
        else:
            item = {**s, "thumbs": thumbs[:4]}
        enriched.append(item)

    return {"series": enriched}


@router.get("/api/series/{name:path}")
async def api_series_detail(request: Request, name: str, type: str = Query("")):
    """系列详情。type=video|image 严格分开，不传则合并。"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    if type == "video":
        sid = None
        with get_session("video") as session:
            s = session.exec(select(VideoSeries).where(VideoSeries.name == name)).first()
            if s:
                sid = s.id
        if sid is None:
            raise HTTPException(status_code=404)
        from components.database.video import get_series_items as _gsi
        items = _gsi(sid)
    elif type == "image":
        sid = None
        with get_session("image") as session:
            s = session.exec(select(ImageSeries).where(ImageSeries.name == name)).first()
            if s:
                sid = s.id
        if sid is None:
            raise HTTPException(status_code=404)
        from components.database.image import get_series_items as _gsi
        items = _gsi(sid)
    else:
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


@router.post("/api/series/add_album")
async def api_add_album_to_series(request: Request):
    """将图集加入系列。自动创建系列。"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    try:
        body = await request.json()
        series_name = body.get("series_name", "").strip()
        album_id = body.get("album_id", "").strip()
        if not series_name or not album_id:
            return JSONResponse({"ok": False, "error": "缺少 series_name 或 album_id"}, status_code=400)
        ok = add_album_to_series(series_name, album_id)
        return {"ok": ok}
    except Exception as e:
        log.error(f"add_album_to_series: {e}")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.get("/api/album/{aid}/series")
async def api_album_series(request: Request, aid: str):
    """查询图集所属系列"""
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    try:
        names = get_item_series(aid, "image")
        return {"series": names}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
