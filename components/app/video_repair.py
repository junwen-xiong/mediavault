"""
库修复 v3 — 扫描桶目录，按MD5匹配更新路径 / 发现新文件入库 / 清理库内重复（SQLModel 版）
"""

import os, logging
from datetime import datetime

_log = logging.getLogger("video_repair")


def repair_library(on_progress=None) -> dict:
    """扫描桶目录修复视频库。"""
    from components.library import current_path, current_id
    from components.hashing import file_hash
    from components.video.scanner import thumb_path_for, capture_thumb
    from components.database.video import add_one, update_one
    from components.database.session import get_session
    from components.models import Video
    from sqlmodel import select, func

    library = current_path()
    if not library:
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0,
                "dup_deleted": 0, "errors": 0}

    video_dir = os.path.join(library, "video")

    def _progress(pct, msg):
        if on_progress:
            on_progress(pct, msg)

    _progress(3, "清理失效记录...")

    with get_session("video") as session:
        # 1. 删除失效记录
        all_videos = session.exec(select(Video)).all()
        db_by_md5 = {}
        deleted = 0
        for v in all_videos:
            if not os.path.exists(v.path):
                session.delete(v)
                deleted += 1
            else:
                db_by_md5[v.md5] = v
        session.commit()
        _progress(6, f"删除 {deleted} 条失效记录")

        # 2. 清理库内重复 MD5
        dup_deleted = 0
        dup_stmt = (
            select(Video.md5, func.count().label("cnt"))
            .group_by(Video.md5)
            .having(func.count() > 1)
        )
        dup_md5s = [r[0] for r in session.exec(dup_stmt).all()]

        for md5_val in dup_md5s:
            dup_videos = session.exec(
                select(Video).where(Video.md5 == md5_val).order_by(Video.added_at)
            ).all()
            # 保留文件存在的，优先最早入库的
            dup_videos.sort(key=lambda v: (not os.path.exists(v.path), v.added_at or ""))
            keep = dup_videos[0]
            for v in dup_videos[1:]:
                session.delete(v)
                dup_deleted += 1
                _log.info("删除库内重复: md5=%s path=%s (保留: %s)",
                          md5_val, v.path, keep.path)
        session.commit()
        _progress(9, f"删除 {dup_deleted} 条库内重复记录")

        # Reload after dedup
        all_videos = session.exec(select(Video)).all()
        db_by_md5 = {v.md5: v for v in all_videos if os.path.exists(v.path)}

    # 3. 扫描桶目录
    all_files = []
    if os.path.isdir(video_dir):
        for name in sorted(os.listdir(video_dir)):
            bucket_path = os.path.join(video_dir, name)
            if not os.path.isdir(bucket_path):
                continue
            for fn in os.listdir(bucket_path):
                fp = os.path.join(bucket_path, fn)
                if os.path.isfile(fp):
                    all_files.append(fp)

    total = len(all_files)
    _log.info("扫描到 %d 个文件", total)
    _progress(12, f"扫描到 {total} 个文件")

    updated = inserted = errors = 0

    for i, fp in enumerate(all_files):
        pct = 15 + int(80 * (i + 1) / max(total, 1))
        fn = os.path.basename(fp)

        try:
            md5_val = file_hash(fp)
            if not md5_val:
                errors += 1
                continue

            if md5_val in db_by_md5:
                v = db_by_md5[md5_val]
                if os.path.normpath(v.path) != os.path.normpath(fp):
                    update_one(v.id, path=fp)
                    updated += 1

                thumb = thumb_path_for(md5_val, fn)
                if not os.path.exists(thumb):
                    capture_thumb(fp, thumb)
                    if os.path.exists(thumb):
                        update_one(v.id, thumb=thumb)
            else:
                from components.database.video import _gen_id
                vid = _gen_id()
                file_size = os.path.getsize(fp)
                from components.video.scanner import get_video_duration
                dur = get_video_duration(fp)

                thumb = thumb_path_for(md5_val, fn)
                capture_thumb(fp, thumb)
                thumb_val = thumb if os.path.exists(thumb) else ""

                result = add_one(
                    path=fp, md5_val=md5_val, id=vid,
                    file_size=file_size, duration_min=dur,
                    thumb=thumb_val,
                )
                if result:
                    inserted += 1

            if (i + 1) % 200 == 0:
                _progress(pct, f"{i+1}/{total}")

        except Exception as e:
            _log.error("修复失败 %s: %s", fn, e)
            errors += 1

    result = {"total": total, "updated": updated, "inserted": inserted,
              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors}
    _log.info("修复完成: %s", result)
    _progress(100, f"完成: 更新{updated} 新增{inserted} 删除{deleted} 去重{dup_deleted} 错误{errors}")
    return result
