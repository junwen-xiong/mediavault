"""图集详情 + 图片 + 缩略图路由"""
import os
from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi import HTTPException

from components.database.image import get_album, get_album_images as _gai
from components.database.session import get_session
from components.tagger import get_tags_for_album
from sqlmodel import select, func
from components.models import Album, ImageTag, AlbumTagLink, ImageFile

from components.server.config import IMAGE_MIME, log, pub
from components.server.helpers import _is_fav, _user_tags, _get_tag_info, _serve_file, safe_media_path

router = APIRouter()

import glob as _glob


def _get_album_data(aid: str) -> dict | None:
    album = get_album(aid)
    if not album:
        return None
    album["hash"] = album.get("fingerprint", "")
    album["is_fav"] = _is_fav(album["hash"])

    img_rows = _gai(aid)
    if img_rows:
        album["_images"] = [
            os.path.join(album["path"], r["filename"]) for r in img_rows
        ]
    else:
        imgs = []
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.gif"):
            imgs.extend(sorted(_glob.glob(os.path.join(album["path"], ext))))
        album["_images"] = imgs

    next_aid = ""
    with get_session("image") as session:
        nxt = session.exec(
            select(Album.id).where(Album.id > aid).order_by(Album.id).limit(1)
        ).first()
        if nxt:
            next_aid = nxt
    album["_next_aid"] = next_aid
    return album


@router.get("/api/next_album")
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
            imgs = _gai(album.id)
            if imgs:
                images = [pub(f"/album_img/{album.id}/{r['sort_order']}") for r in imgs]
            else:
                images = [pub(f"/album_img/{album.id}/{i}") for i in range(album.image_count)]
            return {
                "aid": album.id, "name": album.name,
                "image_count": album.image_count,
                "images": images,
            }
    except Exception:
        return {"aid": "", "name": "", "image_count": 0, "images": []}


@router.get("/album_img/{aid}/{idx}")
async def album_img(aid: str, idx: int, full: str = Query("")):
    try:
        with get_session("image") as session:
            album = session.get(Album, aid)
            if not album:
                raise HTTPException(status_code=404)

        imgs = _gai(aid)
        if imgs and 0 <= idx < len(imgs):
            r = imgs[idx]
            fp = os.path.join(album.path, r["filename"])
            if full == "thumb" and r.get("thumb_path"):
                fp = r["thumb_path"]
            elif full == "thumb":
                fp = r.get("thumb_path", "") or fp
        else:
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

        safe_fp = safe_media_path(fp)
        if safe_fp:
            ext = os.path.splitext(safe_fp)[1].lower()
            mime = IMAGE_MIME.get(ext, "image/jpeg")
            return _serve_file(safe_fp, mime)
        if fp:
            from components.server.config import _slog
            _slog(f"[album_img] path rejected aid={aid} idx={idx}")
    except HTTPException:
        raise
    except Exception:
        pass
    raise HTTPException(status_code=404)


@router.get("/album_thumb/{aid}")
async def album_thumb(aid: str):
    try:
        with get_session("image") as session:
            album = session.get(Album, aid)
            if not album:
                raise HTTPException(status_code=404)
            if album.cover_image_id:
                img = session.get(ImageFile, album.cover_image_id)
                if img and img.thumb_path:
                    fp = safe_media_path(img.thumb_path)
                    if fp:
                        return _serve_file(fp, "image/webp")
            if album.cover:
                fp = safe_media_path(album.cover)
                if fp:
                    ext = os.path.splitext(fp)[1].lower()
                    mime = IMAGE_MIME.get(ext, "image/jpeg")
                    return _serve_file(fp, mime)
    except Exception:
        pass
    from fastapi.responses import Response
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" '
        'viewBox="0 0 320 180"><rect fill="#0d1220" width="320" height="180"/>'
        '<text fill="#667788" x="160" y="95" text-anchor="middle" '
        'font-size="40">\U0001f5bc</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")
