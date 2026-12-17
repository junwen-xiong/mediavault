"""共享辅助 — 收藏 / 数据富化 / 文件服务"""
import os, shutil
from datetime import datetime
from typing import Optional
from fastapi import Request
from fastapi.responses import Response, FileResponse
from fastapi import HTTPException

from components import library
from components.database.video import get_one, find, SORT_MAP as VIDEO_SORT
from components.database.image import find_albums, get_album
from components.database.session import get_session
from components.tagger import (
    tag_list, tag_search, tag_get,
    set_tags_for_video, get_tags_for_video,
    set_tags_for_album, get_tags_for_album,
)
from sqlmodel import select, func, or_
from components.models import Video, VideoTag, VideoTagLink, Album, ImageTag, AlbumTagLink

from components.server.config import (
    _BEHIND_NGINX, VIDEO_MIME, IMAGE_MIME, _slog, pub,
)


# ══════════════════════════════════════════════════
# 收藏 (SQLite)
# ══════════════════════════════════════════════════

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
            from components.server.config import log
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


# ══════════════════════════════════════════════════
# 数据富化
# ══════════════════════════════════════════════════

def _get_media(vid: str) -> Optional[dict]:
    return get_one(vid)


# ══════════════════════════════════════════════════
# 路径沙箱 — DB 里的 path 不可信（实现见 components/paths.py）
# ══════════════════════════════════════════════════

from components.paths import safe_media_path  # noqa: E402  (re-export)


def _user_tags(tag_dicts: list[dict]) -> list[str]:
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
    r["thumb_url"] = pub(f"/thumb/{r['id']}") if (thumb and os.path.exists(thumb)) else ""
    r["ext"] = os.path.splitext(r["path"])[1].lower()
    r["is_video"] = r["ext"] in VIDEO_MIME
    r["is_image"] = r["ext"] in IMAGE_MIME
    r["hash"] = r.get("md5", "")
    r["is_fav"] = (r["hash"] in fav_hashes) if fav_hashes is not None else _is_fav(r["hash"])
    return r


def _get_tag_info() -> dict:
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


# ══════════════════════════════════════════════════
# 文件服务 (X-Accel)
# ══════════════════════════════════════════════════

def _serve_file(path: str, media_type: str = "application/octet-stream",
                filename: str = None):
    if not os.path.exists(path):
        raise HTTPException(status_code=404)

    if _BEHIND_NGINX:
        from urllib.parse import quote
        npath = quote(path.replace("\\", "/"), safe="/:")
        # nginx 按盘符前缀匹配 /protected/{盘符}:/，非 "盘符:/" 开头（如 UNC/相对路径）回退 FileResponse
        if len(npath) >= 3 and npath[0].isalpha() and npath[1] == ":" and npath[2] == "/":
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
