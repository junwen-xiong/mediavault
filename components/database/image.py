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
        cover_image_id=kw.get("cover_image_id"),
        added_at=kw.get("added_at", now),
        notes=kw.get("notes", ""),
        favorite=kw.get("favorite", 0),
    )
    with get_session("image") as session:
        try:
            session.add(album)
            session.commit()
            return aid
        except Exception as e:
            session.rollback()
            _log.debug("add_one 失败(可能重复): %s: %s", name[:60], e)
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
                cover_image_id=a.get("cover_image_id"),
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

def _cleanup_album_files(album) -> bool:
    """清理图集附属文件（SSD 缩略图目录 + 旧封面），移原始文件夹到回收站。

    Returns: True 如果原始文件夹被成功移到回收站。
    """
    import shutil
    from components.image.scanner import album_thumb_dir
    from components.library import recycling_dir
    from components.fileops import safe_move_folder

    recycled = False

    # 0. 移原始文件夹到回收站（整个图集目录）
    if album.path and os.path.isdir(album.path):
        recycle_base = recycling_dir()
        if recycle_base:
            album_recycle = os.path.join(recycle_base, "image")
            os.makedirs(album_recycle, exist_ok=True)
            result = safe_move_folder(album.path, album_recycle)
            if result:
                recycled = True
                _log.info("图集已移入回收站: %s", result)

    # 1. 删 SSD 缩略图整目录
    thumb_dir = album_thumb_dir(album.id)
    if thumb_dir and os.path.isdir(thumb_dir):
        try:
            shutil.rmtree(thumb_dir)
        except OSError:
            pass

    # 2. 删旧封面文件
    if album.cover and os.path.isfile(album.cover):
        try:
            os.remove(album.cover)
        except OSError:
            pass

    return recycled


def delete_one(aid: str):
    """删除一个图集（清理系列关联 + 移原文件夹到回收站 + 清 SSD 缩略图）。"""
    from components.models import ImageSeriesItem

    with get_session("image") as session:
        album = session.get(Album, aid)
        if album:
            # 0. 清理系列关联（FK 约束，必须先删）
            series_items = session.exec(
                select(ImageSeriesItem).where(ImageSeriesItem.album_id == aid)
            ).all()
            for si in series_items:
                session.delete(si)

            # 1. 删 image_file 记录
            imgs = session.exec(
                select(ImageFile).where(ImageFile.album_id == aid)
            ).all()
            for img in imgs:
                session.delete(img)

            # 2. 清理附属文件 + 移原文件夹到回收站
            _cleanup_album_files(album)

            # 3. 删图集（album_tag 自动级联）
            session.delete(album)
            session.commit()


def delete_albums_batch(aids: list[str]) -> int:
    """批量删除图集（清理系列关联 + 移原文件夹到回收站 + 清 SSD 缩略图）。"""
    from components.models import ImageSeriesItem

    if not aids:
        return 0
    aids = list(dict.fromkeys(aids))  # 去重保序
    with get_session("image") as session:
        # 0. 清理系列关联
        series_items = session.exec(
            select(ImageSeriesItem).where(ImageSeriesItem.album_id.in_(aids))
        ).all()
        for si in series_items:
            session.delete(si)

        # 1. 删 image_file 记录
        imgs = session.exec(
            select(ImageFile).where(ImageFile.album_id.in_(aids))
        ).all()
        for img in imgs:
            session.delete(img)

        # 2. 逐图集清理附属文件
        albums = session.exec(select(Album).where(Album.id.in_(aids))).all()
        for a in albums:
            _cleanup_album_files(a)

        # 3. 删图集
        for a in albums:
            session.delete(a)
        session.commit()
    return len(aids)


# ══════════════════════════════════════════════════════════════════
# SERIES
# ══════════════════════════════════════════════════════════════════

def create_series(name: str) -> int:
    """新建系列。返回 series_id。"""
    from components.models import ImageSeries
    with get_session("image") as session:
        s = ImageSeries(name=name)
        session.add(s)
        session.commit()
        session.refresh(s)
        return s.id


def add_to_series(series_id: int, album_id: str, sort_order: float = None) -> bool:
    """绑定图集到系列。"""
    from components.models import ImageSeriesItem
    with get_session("image") as session:
        if sort_order is None:
            r = session.exec(
                select(func.max(ImageSeriesItem.sort_order)).where(
                    ImageSeriesItem.series_id == series_id)
            ).first()
            sort_order = (r or 0) + 1.0
        try:
            session.add(ImageSeriesItem(
                series_id=series_id, album_id=album_id, sort_order=sort_order))
            session.commit()
            return True
        except Exception:
            session.rollback()
            return False


def get_series_items(series_id: int) -> list[dict]:
    """获取系列内全部图集，按 sort_order 排。"""
    from components.models import ImageSeriesItem
    with get_session("image") as session:
        stmt = (
            select(ImageSeriesItem, Album)
            .join(Album, ImageSeriesItem.album_id == Album.id)
            .where(ImageSeriesItem.series_id == series_id)
            .order_by(ImageSeriesItem.sort_order, Album.id)
        )
        result = []
        for si, a in session.exec(stmt).all():
            result.append({
                "sort_order": si.sort_order,
                "id": a.id, "name": a.name,
                "image_count": a.image_count,
                "file_size": a.file_size,
                "cover": a.cover,
                "item_type": "image",
                "item_id": a.id,
            })
        return result


def list_series() -> list[dict]:
    """列出所有系列（含图集计数）。"""
    from components.models import ImageSeries, ImageSeriesItem
    with get_session("image") as session:
        stmt = (
            select(ImageSeries.id, ImageSeries.name,
                   func.count(ImageSeriesItem.id).label("cnt"))
            .join(ImageSeriesItem, ImageSeries.id == ImageSeriesItem.series_id, isouter=True)
            .group_by(ImageSeries.id, ImageSeries.name)
            .order_by(ImageSeries.name)
        )
        return [
            {"id": sid, "name": name, "image_count": cnt, "total": cnt}
            for sid, name, cnt in session.exec(stmt).all()
        ]


def rename_series(series_id: int, new_name: str) -> bool:
    """重命名系列。"""
    from components.models import ImageSeries
    with get_session("image") as session:
        s = session.get(ImageSeries, series_id)
        if not s:
            return False
        s.name = new_name
        session.add(s)
        session.commit()
        return True


def delete_series(series_id: int) -> int:
    """删除系列（先删 item 再删主表，FK 约束）。"""
    from components.models import ImageSeries, ImageSeriesItem
    with get_session("image") as session:
        items = session.exec(
            select(ImageSeriesItem).where(ImageSeriesItem.series_id == series_id)
        ).all()
        count = len(items)
        for si in items:
            session.delete(si)
        s = session.get(ImageSeries, series_id)
        if s:
            session.delete(s)
        session.commit()
    return count


def remove_from_series(series_id: int, album_id: str) -> None:
    """解绑一个图集。"""
    from components.models import ImageSeriesItem
    with get_session("image") as session:
        si = session.exec(
            select(ImageSeriesItem).where(
                ImageSeriesItem.series_id == series_id,
                ImageSeriesItem.album_id == album_id)
        ).first()
        if si:
            session.delete(si)
            session.commit()


def reorder_series(series_id: int, ordered_ids: list[str]) -> None:
    """批量重排。ordered_ids 为 album_id 列表，按顺序分配 sort_order。"""
    from components.models import ImageSeriesItem
    with get_session("image") as session:
        for i, aid in enumerate(ordered_ids):
            si = session.exec(
                select(ImageSeriesItem).where(
                    ImageSeriesItem.series_id == series_id,
                    ImageSeriesItem.album_id == aid)
            ).first()
            if si:
                si.sort_order = i + 1
                session.add(si)
        session.commit()


# ══════════════════════════════════════════════════════════════════
# UPDATE
# ══════════════════════════════════════════════════════════════════

_ALLOWED_FIELDS = {
    "name", "path", "image_count", "file_size", "cover", "cover_image_id",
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
             "color": t.color, "icon": t.icon,
             "tag_type": t.tag_type}
            for t in tags
        ]


def set_tags(fp_val: str, tag_names: list[str], tag_type: str = "content"):
    """设置图集标签（替换全部）。tag_type 用于新建标签的分类。"""
    from components.tagger import tag_find_or_create

    tag_ids = []
    for name in tag_names:
        t = tag_find_or_create(name, tag_type=tag_type)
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
    """逐项检测并修复一条图集记录（ImageFile 版）。"""
    from components.image.scanner import scan_album_images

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

    _step("③ 扫描文件夹")
    info = scan_album_images(fp_path, entry.get("name", os.path.basename(fp_path)),
                             skip_hash=False)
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

            _step("④ 更新基础信息")
            album.image_count = info["image_count"]
            album.file_size = info["total_size"]
            result["fixed"].append("image_count+file_size")

            session.add(album)
            session.commit()

            # 同步 image_file + 补缩略图 + 补封面
            _step("⑤ 同步图片明细")
            new_cnt, miss_cnt, thumb_ok = sync_image_files(
                aid, fp_path, info["images"])
            fix_cover(aid, fp_path, info["images"])
            result["fixed"].append(
                f"image_file: +{new_cnt}新 -{miss_cnt}缺 {thumb_ok}缩略图")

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


def sync_image_files(album_id: str, folder: str, scanned_images: list[dict],
                     do_sync: bool = True, do_thumb: bool = True) -> tuple[int, int, int]:
    """同步 image_file: 缺啥补啥。返回 (新增图片数, 缺失标记数, 缩略图成功数)。"""
    db_images = get_album_images(album_id)
    db_by_fn = {img["filename"]: img for img in db_images}
    scanned_by_fn = {img["filename"]: img for img in scanned_images}

    new_cnt = miss_cnt = 0

    if do_sync:
        # 1. 新增
        new_images = []
        for fn, s in scanned_by_fn.items():
            if fn not in db_by_fn:
                s["sort_order"] = len(db_by_fn) + len(new_images)
                new_images.append(s)
        if new_images:
            add_images_batch(album_id, new_images)
        new_cnt = len(new_images)

        # 2. 标记缺失
        for fn, db_img in db_by_fn.items():
            if fn not in scanned_by_fn:
                update_image_status(db_img["id"], 1)
                miss_cnt += 1

    # 3. 补缩略图
    thumb_ok = 0
    if do_thumb:
        from components.image.scanner import image_thumb_path, generate_webp_thumb
        all_imgs = get_album_images(album_id)
        for img in all_imgs:
            if img["thumb_status"] == 1 and img["thumb_path"] and os.path.exists(img["thumb_path"]):
                thumb_ok += 1
                continue
            thumb_path = image_thumb_path(album_id, img["sort_order"])
            if os.path.exists(thumb_path):
                update_thumb(img["id"], thumb_path, 1)
                thumb_ok += 1
            else:
                src = os.path.join(folder, img["filename"])
                if os.path.exists(src) and generate_webp_thumb(src, thumb_path):
                    update_thumb(img["id"], thumb_path, 1)
                    thumb_ok += 1
                elif not img["file_hash"]:
                    update_thumb(img["id"], "", -1)

    return new_cnt, miss_cnt, thumb_ok


def fix_cover(album_id: str, folder: str, images: list[dict]):
    """补封面: 取第一张有缩略图的 image_file.id 设为 cover_image_id。"""
    db_images = get_album_images(album_id)
    if not images or not db_images:
        return
    first_fn = images[0]["filename"]
    for db_img in db_images:
        if db_img["filename"] == first_fn and db_img["thumb_status"] == 1:
            update_one(album_id, cover_image_id=db_img["id"])
            return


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


# ══════════════════════════════════════════════════════════════════
# ImageFile CRUD — 单张图片明细
# ══════════════════════════════════════════════════════════════════

from components.models import ImageFile


def add_images_batch(album_id: str, images: list[dict]) -> int:
    """批量插入图片记录。每项: {filename, file_hash, file_size, width, height, orientation, format, sort_order}"""
    if not images:
        return 0
    with get_session("image") as session:
        for i, img in enumerate(images):
            f = ImageFile(
                album_id=album_id,
                filename=img.get("filename", ""),
                file_hash=img.get("file_hash", ""),
                file_size=img.get("file_size", 0),
                width=img.get("width", 0),
                height=img.get("height", 0),
                orientation=img.get("orientation", 0),
                format=img.get("format", ""),
                thumb_status=0,
                image_status=0,
                sort_order=img.get("sort_order", i),
            )
            session.add(f)
        session.commit()
    return len(images)


def get_album_images(album_id: str) -> list[dict]:
    """获取图集内全部图片，按 sort_order 排序。"""
    with get_session("image") as session:
        stmt = select(ImageFile).where(
            ImageFile.album_id == album_id
        ).order_by(ImageFile.sort_order)
        rows = session.exec(stmt).all()
        return [{
            "id": r.id, "album_id": r.album_id, "filename": r.filename,
            "file_hash": r.file_hash, "file_size": r.file_size,
            "width": r.width, "height": r.height,
            "orientation": r.orientation, "format": r.format,
            "thumb_path": r.thumb_path, "thumb_status": r.thumb_status,
            "image_status": r.image_status, "sort_order": r.sort_order,
        } for r in rows]


def find_duplicate_hashes(hashes: list[str]) -> set[str]:
    """全局查重 — 返回已存在的 file_hash 集合。"""
    if not hashes:
        return set()
    with get_session("image") as session:
        rows = session.exec(
            select(ImageFile.file_hash).where(ImageFile.file_hash.in_(hashes))
        ).all()
    return set(rows)


def find_dup_details(hashes: list[str]) -> list[dict]:
    """查重详情 — 返回每张重复图的归属图集信息。

    Returns: [{"file_hash": str, "filename": str, "thumb_path": str,
                "album_id": str, "album_name": str, "album_path": str}, ...]
    """
    if not hashes:
        return []
    with get_session("image") as session:
        stmt = (
            select(ImageFile, Album)
            .join(Album, ImageFile.album_id == Album.id)
            .where(ImageFile.file_hash.in_(hashes))
        )
        rows = session.exec(stmt).all()
        return [{
            "image_id": img.id, "file_hash": img.file_hash,
            "filename": img.filename, "thumb_path": img.thumb_path,
            "album_id": album.id, "album_name": album.name,
            "album_path": album.path,
        } for img, album in rows]


def get_covers_by_ids(cover_ids: list[int]) -> dict[int, str]:
    """批量查询封面缩略图路径（image_file.id → thumb_path），一次 DB 往返。

    Args:
        cover_ids: image_file.id 列表（albums.cover_image_id）

    Returns:
        {image_file_id: thumb_path}，不存在或为空时对应值返回空字符串
    """
    if not cover_ids:
        return {}
    with get_session("image") as session:
        rows = session.exec(
            select(ImageFile.id, ImageFile.thumb_path)
            .where(ImageFile.id.in_(cover_ids))
        ).all()
        return {r[0]: r[1] or "" for r in rows}


def update_thumb(file_id: int, thumb_path: str, status: int = 1):
    """更新缩略图路径和状态。"""
    with get_session("image") as session:
        f = session.get(ImageFile, file_id)
        if f:
            f.thumb_path = thumb_path
            f.thumb_status = status
            session.add(f)
            session.commit()


def update_image_status(file_id: int, status: int):
    """更新图片状态 (0正常/1缺失/2损坏)。"""
    with get_session("image") as session:
        f = session.get(ImageFile, file_id)
        if f:
            f.image_status = status
            session.add(f)
            session.commit()


def delete_image(file_id: int) -> bool:
    """删除单张图片：清缩略图 + 删记录 + 更新图集计数和封面。

    如果删的是封面图，自动用下一张替换 cover_image_id。
    """
    with get_session("image") as session:
        img = session.get(ImageFile, file_id)
        if not img:
            return False
        album_id = img.album_id

        # 1. 清 SSD 缩略图
        if img.thumb_path and os.path.isfile(img.thumb_path):
            try:
                os.remove(img.thumb_path)
            except OSError:
                pass

        # 2. 删记录
        session.delete(img)
        session.flush()

        # 3. 更新图集计数
        album = session.get(Album, album_id)
        if album:
            remaining = session.exec(
                select(func.count()).select_from(ImageFile).where(
                    ImageFile.album_id == album_id)
            ).one()
            album.image_count = remaining

            # 4. 如果删的是封面，换第一张
            if album.cover_image_id == file_id:
                next_img = session.exec(
                    select(ImageFile).where(
                        ImageFile.album_id == album_id,
                        ImageFile.thumb_status == 1,
                    ).order_by(ImageFile.sort_order).limit(1)
                ).first()
                album.cover_image_id = next_img.id if next_img else None

            session.add(album)
        session.commit()
    return True


def delete_album_images(album_id: str) -> int:
    """删除图集下所有图片记录。返回删除数。"""
    with get_session("image") as session:
        stmt = select(ImageFile).where(ImageFile.album_id == album_id)
        rows = session.exec(stmt).all()
        for r in rows:
            if r.thumb_path and os.path.isfile(r.thumb_path):
                try:
                    os.remove(r.thumb_path)
                except OSError:
                    pass
            session.delete(r)
        # 重置图集计数和封面
        album = session.get(Album, album_id)
        if album:
            album.image_count = 0
            album.cover_image_id = None
            session.add(album)
        session.commit()
    return len(rows)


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
