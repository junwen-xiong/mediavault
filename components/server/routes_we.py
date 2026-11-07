"""Wallpaper Engine 壁纸库 API — 列表 / 封面 / 视频 / 网页。

只读转发本地创意工坊文件，不做转码和渲染：
    /api/we/list                 壁纸清单
    /api/we/preview/{id}         封面图（gif 会动）
    /api/we/video/{id}.mp4       视频壁纸（URL 以 .mp4 结尾，前端据此走 <video>）
    /api/we/web/{id}/            网页壁纸入口（iframe 加载）
    /api/we/web/{id}/{asset}     网页壁纸静态资源
"""
import mimetypes

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from components import wallpaper_engine as we
from components.server.config import log
from components.server.helpers import _guess_mime, _serve_file

router = APIRouter()

_CACHE_HEADERS = {"Cache-Control": "public, max-age=3600"}


@router.get("/api/we/list")
async def api_we_list(refresh: int = 0):
    try:
        if refresh:
            we.clear_cache()
        return we.scan(use_cache=not refresh)
    except Exception as exc:  # 扫描失败不能让设置页整体崩掉
        log.error("we scan failed: %s", exc)
        return JSONResponse({"ok": False, "available": False, "items": [], "error": str(exc)},
                            status_code=500)


@router.get("/api/we/preview/{item_id}")
async def api_we_preview(item_id: str):
    path = we.preview_file(item_id)
    if not path:
        raise HTTPException(status_code=404, detail="无封面")
    resp = _serve_file(path, _guess_mime(path))
    resp.headers.update(_CACHE_HEADERS)
    return resp


@router.get("/api/we/video/{item_id}.mp4")
async def api_we_video(item_id: str):
    path = we.video_file(item_id)
    if not path:
        raise HTTPException(status_code=404, detail="无视频")
    resp = _serve_file(path, _guess_mime(path))
    resp.headers.update(_CACHE_HEADERS)
    return resp


@router.get("/api/we/web/{item_id}/")
async def api_we_web_index(item_id: str):
    path = we.web_index(item_id)
    if not path:
        raise HTTPException(status_code=404, detail="无网页入口")
    resp = _serve_file(path, "text/html; charset=utf-8")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@router.get("/api/we/web/{item_id}/{asset:path}")
async def api_we_web_asset(item_id: str, asset: str):
    path = we.web_asset(item_id, asset)
    if not path:
        raise HTTPException(status_code=404, detail="资源不存在")
    mime = mimetypes.guess_type(path)[0] or _guess_mime(path)
    resp = _serve_file(path, mime)
    resp.headers.update(_CACHE_HEADERS)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
