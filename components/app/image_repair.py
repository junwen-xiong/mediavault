"""
图集库修复 v3 — 扫描桶目录，按 fingerprint 匹配更新路径 / 清理库内重复（SQLModel 版）
"""

import os, logging
from datetime import datetime

_log = logging.getLogger("image_repair")


def repair_library(on_progress=None) -> dict:
    """扫描桶目录修复图集库。"""
    from components.library import current_path
    from components.image.scanner import (
        _scan_single_album, generate_album_thumb, album_thumb_path,
    )
    from components.database.image import add_one, update_one
    from components.database.session import get_session
    from components.models import Album
    from sqlmodel import select, func

    library = current_path()
    if not library:
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0,
                "dup_deleted": 0, "errors": 0}

    image_dir = os.path.join(library, "image")

    def _progress(pct, msg):
        if on_progress:
            on_progress(pct, msg)

    _progress(3, "清理失效记录...")

    with get_session("image") as session:
        # 1. 删除失效记录
        all_albums = session.exec(select(Album)).all()
        db_by_fp = {}
        deleted = 0
        for a in all_albums:
            if not os.path.isdir(a.path):
                session.delete(a)
                deleted += 1
            else:
                db_by_fp[a.fingerprint] = a
        session.commit()
        _progress(6, f"删除 {deleted} 条失效记录")

        # 2. 清理库内重复 fingerprint
        dup_deleted = 0
        dup_stmt = (
            select(Album.fingerprint, func.count().label("cnt"))
            .group_by(Album.fingerprint)
            .having(func.count() > 1)
        )
        dup_fps = [r[0] for r in session.exec(dup_stmt).all()]

        for fp_val in dup_fps:
            dup_albums = session.exec(
                select(Album).where(Album.fingerprint == fp_val).order_by(Album.added_at)
            ).all()
            dup_albums.sort(key=lambda a: (not os.path.isdir(a.path), a.added_at or ""))
            keep = dup_albums[0]
            for a in dup_albums[1:]:
                session.delete(a)
                dup_deleted += 1
                _log.info("删除库内重复: fp=%s path=%s (保留: %s)",
                          fp_val, a.path, keep.path)
        session.commit()
        _progress(9, f"删除 {dup_deleted} 条库内重复记录")

        all_albums = session.exec(select(Album)).all()
        db_by_fp = {a.fingerprint: a for a in all_albums if os.path.isdir(a.path)}

    # 3. 扫描桶目录
    _progress(10, "扫描桶目录...")
    all_dirs = []
    if os.path.isdir(image_dir):
        for name in sorted(os.listdir(image_dir)):
            bucket_path = os.path.join(image_dir, name)
            if not os.path.isdir(bucket_path):
                continue
            for folder_name in os.listdir(bucket_path):
                folder_path = os.path.join(bucket_path, folder_name)
                if os.path.isdir(folder_path):
                    all_dirs.append(folder_path)

    total = len(all_dirs)
    _progress(12, f"扫描到 {total} 个图集")

    updated = inserted = errors = 0
    for i, folder in enumerate(all_dirs):
        pct = 16 + int(80 * (i + 1) / max(total, 1))
        name = os.path.basename(folder)
        try:
            info = _scan_single_album(folder)
            if not info:
                continue
            fp = info["fingerprint"]

            if fp in db_by_fp:
                a = db_by_fp[fp]
                if os.path.normpath(a.path) != os.path.normpath(folder):
                    update_one(a.id, path=folder, name=name)
                    updated += 1
                cover = album_thumb_path(folder, fp)
                if not os.path.exists(cover):
                    first_img = _find_first_image(folder)
                    if first_img:
                        generate_album_thumb(first_img, cover)
                    if os.path.exists(cover):
                        update_one(a.id, cover=cover)
            else:
                aid = add_one(
                    path=folder, name=name, fingerprint=fp,
                    image_count=info["image_count"],
                    file_size=info.get("total_size", 0),
                )
                if aid:
                    # generate cover
                    cover = album_thumb_path(folder, fp)
                    first_img = _find_first_image(folder)
                    if first_img and not os.path.exists(cover):
                        generate_album_thumb(first_img, cover)
                    if os.path.exists(cover):
                        update_one(aid, cover=cover)
                    inserted += 1

            if (i + 1) % 100 == 0:
                _progress(pct, f"{i+1}/{total}")
        except Exception as e:
            _log.error("修复图集失败 %s: %s", name, e)
            errors += 1

    result = {"total": total, "updated": updated, "inserted": inserted,
              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors}
    _progress(100, f"完成: 更新{updated} 新增{inserted} 删除{deleted} 去重{dup_deleted} 错误{errors}")
    return result


def _find_first_image(folder: str) -> str:
    from components.config import IMAGE_EXT
    try:
        for fn in sorted(os.listdir(folder)):
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                return os.path.join(folder, fn)
    except OSError:
        pass
    return ""
