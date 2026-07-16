"""
库修复 v3 — 扫描桶目录，按MD5匹配更新路径 / 发现新文件入库

流程:
  1. 删除 DB 中文件已不存在的记录
  2. 扫描 {library}/video/1/, 2/, 3/... 桶目录
  3. 计算每个文件的 MD5
  4. DB 查 MD5 → 存在则更新 path，不存在则 INSERT 新记录
  5. 同步生成缩略图

用法:
    from components.video.repair import repair_library
    result = repair_library(on_progress=lambda pct, msg: ...)
"""

import os, logging
from datetime import datetime

_log = logging.getLogger("video_repair")


def repair_library(on_progress=None) -> dict:
    """扫描桶目录修复视频库。

    on_progress(pct: int, msg: str) — 进度回调

    Returns: {total, updated, inserted, deleted, errors}
    """
    from components.library import current_path, current_id, DATA_DIR
    from components.hashing import file_hash
    from components.video.scanner import thumb_path_for, capture_thumb
    from components.database.video import _connect, add_one

    library = current_path()
    if not library:
        _log.error("未打开任何库")
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0, "errors": 0}

    video_dir = os.path.join(library, "video")
    conn = _connect()

    def _progress(pct, msg):
        if on_progress:
            on_progress(pct, msg)

    _progress(5, "扫描桶目录...")

    # 1. 收集所有桶目录下的文件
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
    _progress(10, f"扫描到 {total} 个文件")

    # 2. 删除失效记录
    db_rows = conn.execute("SELECT id, md5, path FROM videos").fetchall()
    db_by_md5 = {r[1]: dict(r) for r in db_rows}
    deleted = 0
    for r in db_rows:
        if not os.path.exists(r[2]):
            conn.execute("DELETE FROM videos WHERE id=?", (r[0],))
            deleted += 1
    conn.commit()
    _progress(15, f"删除 {deleted} 条失效记录")

    # 3. 逐文件匹配
    updated = 0
    inserted = 0
    errors = 0
    lid = current_id()

    for i, fp in enumerate(all_files):
        pct = 15 + int(80 * (i + 1) / max(total, 1))
        fn = os.path.basename(fp)

        try:
            md5_val = file_hash(fp)
            if not md5_val:
                errors += 1
                continue

            if md5_val in db_by_md5:
                # 已有记录 → 更新路径
                rec = db_by_md5[md5_val]
                if os.path.normpath(rec["path"]) != os.path.normpath(fp):
                    conn.execute("UPDATE videos SET path=? WHERE md5=?", (fp, md5_val))
                    updated += 1

                # 补充缩略图
                thumb = thumb_path_for(md5_val, fn)
                if not os.path.exists(thumb):
                    capture_thumb(fp, thumb)
                    if os.path.exists(thumb):
                        conn.execute("UPDATE videos SET thumb=? WHERE md5=?", (thumb, md5_val))
            else:
                # 新文件 → 入库
                from components.database.video import _gen_id
                vid = _gen_id()
                file_size = os.path.getsize(fp)
                from components.video.scanner import get_video_duration
                dur = get_video_duration(fp)

                thumb = thumb_path_for(md5_val, fn)
                capture_thumb(fp, thumb)
                thumb_val = thumb if os.path.exists(thumb) else ""

                now = datetime.now().strftime("%Y-%m-%d %H:%M")
                conn.execute(
                    "INSERT OR IGNORE INTO videos(id, md5, path, file_size, duration_min, thumb, added_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (vid, md5_val, fp, file_size, dur, thumb_val, now))
                inserted += 1

            if (i + 1) % 200 == 0:
                conn.commit()
                _progress(pct, f"{i+1}/{total}")

        except Exception as e:
            _log.error("修复失败 %s: %s", fn, e)
            errors += 1

    conn.commit()
    conn.close()

    result = {"total": total, "updated": updated, "inserted": inserted,
              "deleted": deleted, "errors": errors}
    _log.info("修复完成: %s", result)
    _progress(100, f"完成: 更新{updated} 新增{inserted} 删除{deleted} 错误{errors}")
    return result
