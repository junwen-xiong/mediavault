"""系列路由"""
import os
from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi import HTTPException

from components.database.series import list_all_series, get_series_items
from components.database.session import get_session
from components.models import Video, VideoSeriesItem, Album, ImageSeriesItem
from sqlmodel import select

from components.server.config import _theme_vars, templates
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
async def api_series_list(request: Request):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    all_series = list_all_series()
    # 给每个系列补封面缩略图（取第一个视频/图集的封面）
    enriched = []
    for s in all_series:
        thumbs = []
        name = s["name"]
        if s.get("video_count", 0) > 0:
            with get_session("video") as session:
                stmt = (
                    select(Video.id)
                    .join(VideoSeriesItem, Video.id == VideoSeriesItem.video_id)
                    .where(VideoSeriesItem.series_name == name)
                    .order_by(VideoSeriesItem.sort_order)
                    .limit(4)
                )
                for vid in session.exec(stmt).all():
                    thumbs.append(f"/thumb/{vid}")
        if s.get("image_count", 0) > 0:
            with get_session("image") as session:
                stmt = (
                    select(Album.id)
                    .join(ImageSeriesItem, Album.id == ImageSeriesItem.album_id)
                    .where(ImageSeriesItem.series_name == name)
                    .order_by(ImageSeriesItem.sort_order)
                    .limit(4)
                )
                for aid in session.exec(stmt).all():
                    thumbs.append(f"/album_thumb/{aid}")
        enriched.append({**s, "thumbs": thumbs[:4]})
    return {"series": enriched}


@router.get("/api/series/{name:path}")
async def api_series_detail(request: Request, name: str):
    if not _check_auth(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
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
