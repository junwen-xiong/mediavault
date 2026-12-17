"""Wallpaper Engine 壁纸库 API — 列表 / 封面 / 视频 / 网页 / 场景文件 / 实时渲染适配页。

只读转发本地创意工坊文件，不做转码和渲染：
    /api/we/list                     壁纸清单
    /api/we/preview/{id}             封面图（gif 会动）
    /api/we/video/{id}.mp4           视频壁纸（URL 以 .mp4 结尾，前端据此走 <video>）
    /api/we/web/{id}/                网页壁纸入口（iframe 加载）
    /api/we/web/{id}/{asset}         网页壁纸静态资源
    /api/we/scene/{id}/{asset}       场景壁纸工程文件（WebWallGL 实时渲染用）
    /api/we/live/                    实时渲染适配页（WebWallGL + 胶水，来自第三方 fork）
    /api/we/live/{asset}             适配页静态资源
"""
import mimetypes
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from wallpaper_engine import cover as wallpaper_cover
from wallpaper_engine import scanner as we
from wallpaper_engine import workshop

from components.server.config import log
from components.server.helpers import _guess_mime, _serve_file

router = APIRouter()

_CACHE_HEADERS = {"Cache-Control": "public, max-age=3600"}


def _webwallgl_adapter_dir() -> Path:
    """实时渲染适配页目录。

    默认用同工作区的第三方 fork（web-server/third_party/webwallgl/integration/renderer），
    可用 MV_WEBWALLGL_DIR 覆盖；目录不存在时路由返回 404（其余功能不受影响）。
    """
    override = os.environ.get("MV_WEBWALLGL_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[4] / "third_party" / "webwallgl" / "integration" / "renderer"


def _adapter_file(rel: str) -> FileResponse:
    root = _webwallgl_adapter_dir().resolve()
    target = (root / rel).resolve()
    if not target.is_file() or (target != root and root not in target.parents):
        raise HTTPException(status_code=404, detail="实时渲染适配页不存在")
    mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    headers = {"X-Content-Type-Options": "nosniff"}
    if target.suffix.lower() in (".html", ".js", ".mjs"):
        headers["Cache-Control"] = "no-cache"
    else:
        headers["Cache-Control"] = "public, max-age=3600"
    return FileResponse(str(target), media_type=mime, headers=headers)


@router.get("/api/we/list")
async def api_we_list(refresh: int = 0):
    try:
        if refresh:
            we.clear_cache()
        data = we.scan(use_cache=not refresh)
        items = []
        for raw in data.get("items") or []:
            item = dict(raw)
            item_id = str(item.get("id") or "")
            if item_id:
                item.setdefault("preview_url", f"/api/we/preview/{item_id}")
                if item.get("kind") == "scene":
                    item["url"] = f"/api/we/cover/{item_id}"
            items.append(item)
        return {**data, "items": items}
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


@router.get("/api/we/workshop/search")
def api_we_workshop_search(q: str = "", page: int = 1, sort: str = "trend", days: int = 0):
    """Steam 创意工坊浏览/搜索（只读抓取 SSR 页面，不需要 API key）。"""
    try:
        data = workshop.search(query=q, page=page, sort=sort, days=days or None)
        return {"ok": True, **data}
    except Exception as exc:  # 网络不可达 / Steam 改版
        raise HTTPException(status_code=502, detail=f"Steam 工坊不可达：{exc}") from exc


@router.post("/api/we/workshop/download")
async def api_we_workshop_download(request):
    """调用本机配置的工坊下载器（WORKSHOP_DOWNLOAD_CMD）；已安装则直接返回。"""
    try:
        body = await request.json()
    except Exception:
        body = {}
    item_id = str((body or {}).get("id") or "").strip()
    if not item_id.isdigit():
        raise HTTPException(status_code=400, detail="工坊 id 必须是数字")
    existing = we.get_item(item_id)
    if existing:
        return {"ok": True, "installed": True, "item": {k: v for k, v in existing.items() if not k.startswith("_")}}
    result = workshop.download(item_id)
    if not result.get("ok"):
        status = 501 if result.get("code") == "no_downloader" else 502
        from fastapi.responses import JSONResponse

        return JSONResponse({"installed": False, **result}, status_code=status)
    return {"installed": True, **result}


@router.get("/api/we/cover/{item_id}")
def api_we_cover(item_id: str):
    """场景壁纸的高清静态图（从 scene.pkg 提取最大贴图，按 pkg 修改时间缓存）。

    提取失败/无 Node 时回退到普通封面，保证永远有图。
    """
    path = None
    item = we.get_item(item_id)
    if item and item.get("kind") == "scene":
        path = wallpaper_cover.cover_for_item(item)
    if not path:
        path = we.preview_file(item_id)
    if not path:
        raise HTTPException(status_code=404, detail="无封面")
    resp = _serve_file(path, mimetypes.guess_type(path)[0] or _guess_mime(path))
    resp.headers.update(_CACHE_HEADERS)
    return resp


@router.get("/api/we/scene/{item_id}/{asset:path}")
async def api_we_scene_asset(item_id: str, asset: str):
    """场景工程文件：project.json / scene.pkg / 松散工程资源（实时渲染按相对路径取）。"""
    path = we.scene_file(item_id, asset)
    if not path:
        raise HTTPException(status_code=404, detail="场景文件不存在")
    mime = mimetypes.guess_type(path)[0] or _guess_mime(path)
    resp = _serve_file(path, mime)
    resp.headers.update(_CACHE_HEADERS)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@router.get("/api/we/live/")
async def api_we_live_index():
    return _adapter_file("index.html")


@router.get("/api/we/live/{asset:path}")
async def api_we_live_asset(asset: str):
    return _adapter_file(asset)
