"""
Image/Album database module — SQLModel CRUD for albums table with many-to-many tag support.

图集 CRUD: add_one / add_batch / get_album / find_albums / delete_one /
           delete_albums_batch / update_one / update_album_tags / album_stats / repair
"""

import os, logging, random
from datetime import datetime
from typing import Optional

from sqlmodel import Session, select, func

from components.models import Album, ImageTag, AlbumTagLink, image_metadata
from components.database.session import get_session

_log = logging.getLogger("image_db")



def _gen_id() -> str:
    """a{YYYYMMDDHHMMSS}{0001-9999}"""
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    seq = random.randint(0, 9999)
    return f"a{ts}{seq:04d}"


# ══════════════════════════════════════════════════════════════════
# SORT MAP
# ══════════════════════════════════════════════════════════════════

SORT_MAP = {
    "newest": Album.id.desc(),
    "name": Album.name.asc(),
    "count": Album.image_count.desc(),
    "size": Album.file_size.desc(),
}


# ══════════════════════════════════════════════════════════════════
# CREATE
# ══════════════════════════════════════════════════════════════════

def add_one(path: str, name: str, fingerprint: str, **kw) -> Optional[str]:
    """插入一条图集记录。返回 aid 或 None（重复）。"""
    aid = kw.pop("id", _gen_id())
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    album = Album(
        id=aid,
        name=name,
        path=path,
        fingerprint=fingerprint,
        image_count=kw.get("image_count", 0),
        file_size=kw.get("file_size", 0),
        cover=kw.get("cover", ""),
        added_at=kw.get("added_at", now),
        notes=kw.get("notes", ""),
        favorite=kw.get("favorite", 0),
    )
    with get_session("image") as session:
        try:
            session.add(album)
            session.commit()
            return aid
        except Exception:
            session.rollback()
            return None


def add_batch(items: list[dict]) -> int:
    """批量插入图集。返回成功数。"""
    if not items:
        return 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    ok = 0
    with get_session("image") as session:
        for a in items:
            aid = a.get("id", _gen_id())
            album = Album(
                id=aid,
                name=a["name"],
                path=a["path"],
                fingerprint=a["fingerprint"],
                image_count=a.get("image_count", 0),
                file_size=a.get("file_size", 0),
                cover=a.get("cover", ""),
                added_at=a.get("added_at", now),
                notes=a.get("notes", ""),
                favorite=a.get("favorite", 0),
            )
            try:
                session.add(album)
                session.flush()
                ok += 1
            except Exception:
                session.rollback()
        if ok:
            session.commit()
    return ok


# ══════════════════════════════════════════════════════════════════
# READ
# ══════════════════════════════════════════════════════════════════

def get_album(aid: str) -> Optional[dict]:
    """按 ID 获取图集（含 tags 列表）。"""
    with get_session("image") as session:
        album = session.get(Album, aid)
        if album is None:
            return None
        _ = album.tags if album.tags is not None else []
        return album.to_dict()


def get_by_fingerprint(fp: str) -> Optional[dict]:
    """按指纹获取图集（含 tags 列表）。"""
    with get_session("image") as session:
        stmt = select(Album).where(Album.fingerprint == fp)
        album = session.exec(stmt).first()
        if album is None:
            return None
        _ = album.tags if album.tags is not None else []
        return album.to_dict()


def find_albums(page: int = 1, limit: int = 100, search: str = "",
                tags: Optional[list[str]] = None,
                sort: str = "newest") -> tuple[list[dict], int]:
    """分页搜索图集，支持多标签 AND 筛选。"""
    with get_session("image") as session:
        stmt = select(Album)

        if search:
            stmt = stmt.where(Album.name.contains(search))

        if tags:
            for tag_name in tags:
                stmt = stmt.where(Album.tags.any(ImageTag.name == tag_name))

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = session.exec(count_stmt).one()

        order = SORT_MAP.get(sort, SORT_MAP["newest"])
        offset = (page - 1) * limit
        stmt = stmt.order_by(order).offset(offset).limit(limit)
        albums = session.exec(stmt).all()

        for a in albums:
            _ = a.tags if a.tags is not None else []

        return [a.to_dict() for a in albums], total


# ══════════════════════════════════════════════════════════════════
# DELETE
# ══════════════════════════════════════════════════════════════════

def delete_one(aid: str):
    """删除一个图集。"""
    with get_session("image") as session:
        album = session.get(Album, aid)
        if album:
            if album.cover and os.path.isfile(album.cover):
                try:
                    os.remove(album.cover)
                except OSError:
                    pass
            session.delete(album)
            session.commit()


def delete_albums_batch(aids: list[str]) -> int:
    """批量删除图集。"""
    if not aids:
        return 0
    with get_session("image") as session:
        stmt = select(Album).where(Album.id.in_(aids))
        albums = session.exec(stmt).all()
        for a in albums:
            if a.cover and os.path.isfile(a.cover):
                try:
                    os.remove(a.cover)
                except OSError:
                    pass
            session.delete(a)
        session.commit()
    return len(aids)


# ══════════════════════════════════════════════════════════════════
# UPDATE
# ══════════════════════════════════════════════════════════════════

_ALLOWED_FIELDS = {
    "name", "path", "image_count", "file_size", "cover",
    "notes", "favorite", "added_at",
}


def update_one(aid: str, **kw):
    """更新图集标量字段。"""
    updates = {k: v for k, v in kw.items() if k in _ALLOWED_FIELDS}
    if not updates:
        return
    with get_session("image") as session:
        album = session.get(Album, aid)
        if album:
            for k, v in updates.items():
                setattr(album, k, v)
            session.add(album)
            session.commit()


def update_album_tags(aid: str, new_tags: list[str]) -> bool:
    """更新图集标签（替换全部）。"""
    with get_session("image") as session:
        album = session.get(Album, aid)
        if not album:
            return False

        fp = album.fingerprint

        if new_tags:
            from components.tagger import tag_find_or_create
            tag_ids = [tag_find_or_create(name)["id"] for name in new_tags]

            # 删旧
            old = session.exec(
                select(AlbumTagLink).where(AlbumTagLink.album_fingerprint == fp)
            ).all()
            for link in old:
                session.delete(link)

            # 建新
            for tid in tag_ids:
                session.add(AlbumTagLink(album_fingerprint=fp, tag_id=tid))
        else:
            old = session.exec(
                select(AlbumTagLink).where(AlbumTagLink.album_fingerprint == fp)
            ).all()
            for link in old:
                session.delete(link)

        session.commit()
    _log.info("图集标签已更新: %s → %s", aid,
              "/".join(new_tags) if new_tags else "(清空)")
    return True


# ══════════════════════════════════════════════════════════════════
# TAG ASSOCIATION
# ══════════════════════════════════════════════════════════════════

def get_tags(fp_val: str) -> list[dict]:
    """获取图集的所有标签。"""
    with get_session("image") as session:
        stmt = (
            select(ImageTag)
            .join(AlbumTagLink, ImageTag.id == AlbumTagLink.tag_id)
            .where(AlbumTagLink.album_fingerprint == fp_val)
            .order_by(ImageTag.name)
        )
        tags = session.exec(stmt).all()
        return [
            {"id": t.id, "name": t.name, "slug": t.slug,
             "color": t.color, "icon": t.icon}
            for t in tags
        ]


def set_tags(fp_val: str, tag_names: list[str]):
    """设置图集标签（替换全部）。"""
    from components.tagger import tag_find_or_create

    tag_ids = []
    for name in tag_names:
        t = tag_find_or_create(name)
        if t:
            tag_ids.append(t["id"])

    with get_session("image") as session:
        old = session.exec(
            select(AlbumTagLink).where(AlbumTagLink.album_fingerprint == fp_val)
        ).all()
        for link in old:
            session.delete(link)
        for tid in tag_ids:
            session.add(AlbumTagLink(album_fingerprint=fp_val, tag_id=tid))
        session.commit()


# ══════════════════════════════════════════════════════════════════
# STATS
# ══════════════════════════════════════════════════════════════════

def album_stats() -> dict:
    """图集库统计。"""
    with get_session("image") as session:
        total = session.exec(select(func.count()).select_from(Album)).one()

        all_paths = session.exec(select(Album.path)).all()
        broken = sum(1 for p in all_paths if not os.path.exists(p))

        total_images = session.exec(
            select(func.coalesce(func.sum(Album.image_count), 0))
        ).one()

        tag_stmt = (
            select(ImageTag.name, func.count(func.distinct(AlbumTagLink.album_fingerprint)).label("c"))
            .join(AlbumTagLink, ImageTag.id == AlbumTagLink.tag_id)
            .group_by(ImageTag.name)
            .order_by(func.count(func.distinct(AlbumTagLink.album_fingerprint)).desc())
        )
        tag_rows = session.exec(tag_stmt).all()
        tag_dist = {name: c for name, c in tag_rows}

    return {
        "total": total,
        "broken": broken,
        "total_images": total_images,
        "tags": tag_dist,
    }


# ══════════════════════════════════════════════════════════════════
# REPAIR
# ══════════════════════════════════════════════════════════════════

def repair_record(aid: str, on_step=None) -> dict:
    """逐项检测并修复一条图集记录。"""
    from components.image.scanner import (
        _scan_single_album, generate_album_thumb, album_thumb_path,
    )

    result = {"ok": False, "fixed": [], "errors": []}

    def _step(s):
        if on_step:
            on_step(s)

    _step("① 查询记录")
    entry = get_album(aid)
    if not entry:
        result["errors"].append("记录不存在")
        return result

    _step("② 检查文件夹")
    fp_path = entry["path"]
    if not os.path.isdir(fp_path):
        result["errors"].append("文件夹缺失")
        return result

    _step("③ 检测有效性")
    info = _scan_single_album(fp_path, entry.get("name", os.path.basename(fp_path)))
    if not info or info["image_count"] == 0:
        result["errors"].append("文件夹无图片")
        return result

    with get_session("image") as session:
        album = session.get(Album, aid)
        if album is None:
            result["errors"].append("记录不存在")
            return result

        try:
            if not album.fingerprint:
                _step("④ 计算指纹")
                album.fingerprint = info["fingerprint"]
                result["fixed"].append("fingerprint")

            if not album.image_count:
                _step("④ 更新张数")
                album.image_count = info["image_count"]
                result["fixed"].append("image_count")

            if not album.file_size:
                _step("④ 更新大小")
                album.file_size = info["total_size"]
                result["fixed"].append("file_size")

            cover = album.cover or ""
            fp_val = album.fingerprint or info["fingerprint"]
            if not cover or not os.path.exists(cover):
                _step("④ 生成封面")
                first = _find_first_image_local(fp_path)
                if first:
                    thumb_dst = album_thumb_path(fp_path, fp_val)
                    if generate_album_thumb(first, thumb_dst):
                        album.cover = thumb_dst
                        result["fixed"].append("封面")

            session.add(album)
            session.commit()
            result["ok"] = True
        except Exception as e:
            session.rollback()
            result["errors"].append(str(e))

    return result


def _find_first_image_local(folder: str) -> str:
    """在文件夹中找第一张图片。"""
    from components.config import IMAGE_EXT
    try:
        for fn in sorted(os.listdir(folder)):
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                return os.path.join(folder, fn)
    except OSError:
        pass
    return ""


def repair_all_records(on_progress=None) -> dict:
    """批量修复所有图集记录。"""
    with get_session("image") as session:
        rows = session.exec(select(Album.id).order_by(Album.id)).all()

    total = len(rows)
    fixed = skipped = errors = 0

    for i, aid in enumerate(rows):
        res = repair_record(aid)
        if res["ok"]:
            if res["fixed"]:
                fixed += 1
            else:
                skipped += 1
        else:
            errors += 1
        if on_progress:
            on_progress(i + 1, total,
                        f"[{i+1}/{total}] 修复{fixed} 跳过{skipped} 失败{errors}")

    return {"total": total, "fixed": fixed, "skipped": skipped, "errors": errors}


def check_all_records(on_progress=None) -> dict:
    """全量检查所有图集记录。"""
    from components.image.scanner import _scan_single_album
    from components.library import current_path

    library_root = current_path()
    image_dir = os.path.join(library_root, "image") if library_root else ""

    with get_session("image") as session:
        rows = session.exec(select(Album).order_by(Album.id)).all()

    total = len(rows)
    result = {
        "total": total, "ok": 0,
        "missing_file": [], "corrupted": [], "try_find": [],
        "missing_cover": [], "missing_size": [], "missing_count": [],
    }

    fp_to_path = {}
    if os.path.isdir(image_dir):
        for bucket_name in os.listdir(image_dir):
            bucket = os.path.join(image_dir, bucket_name)
            if not os.path.isdir(bucket):
                continue
            try:
                for fn in os.listdir(bucket):
                    folder = os.path.join(bucket, fn)
                    if os.path.isdir(folder):
                        info = _scan_single_album(folder)
                        if info:
                            fp_to_path[info["fingerprint"]] = folder
            except OSError:
                pass

    for i, album in enumerate(rows):
        rid = album.id
        name = album.name
        path = album.path
        fp_val = album.fingerprint
        cover = album.cover
        info = {"id": rid, "name": name, "path": path}

        if on_progress:
            on_progress(i + 1, total, f"[{i+1}/{total}] 检查: {name}")

        if not os.path.isdir(path):
            result["missing_file"].append(info)
            if fp_val and fp_val in fp_to_path:
                result["try_find"].append({
                    **info, "fingerprint": fp_val,
                    "found_path": fp_to_path[fp_val],
                })
            continue

        album_info = _scan_single_album(path, name)
        if not album_info or album_info["image_count"] == 0:
            result["corrupted"].append(info)
            continue

        if not cover or not os.path.exists(cover):
            result["missing_cover"].append(info)
        if not album.file_size:
            result["missing_size"].append(info)
        if not album.image_count:
            result["missing_count"].append(info)

        result["ok"] += 1

    return result
