"""
图集库修复 v3 — 扫描桶目录，按fingerprint匹配更新路径

流程:
  1. 删除 DB 中文件夹已不存在的记录
  2. 扫描 {library}/image/1/, 2/, 3/... 桶目录
  3. 计算每个图集文件夹的 fingerprint
  4. DB 查 fingerprint → 存在则更新 path，不存在则 INSERT
  5. 同步生成封面缩略图
"""

import os, logging
from datetime import datetime

_log = logging.getLogger("image_repair")


def repair_library(on_progress=None) -> dict:
    """扫描桶目录修复图集库。"""
    from components.library import current_path, current_id, DATA_DIR
    from components.image.scanner import _scan_single_album, generate_album_thumb, album_thumb_path
    from components.database.image import _connect

    library = current_path()
    if not library:
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0, "errors": 0}

    image_dir = os.path.join(library, "image")
    conn = _connect()

    def _progress(pct, msg):
        if on_progress: on_progress(pct, msg)

    _progress(5, "扫描桶目录...")

    all_albums = []
    if os.path.isdir(image_dir):
        for name in sorted(os.listdir(image_dir)):
            bucket_path = os.path.join(image_dir, name)
            if not os.path.isdir(bucket_path):
                continue
            for folder_name in os.listdir(bucket_path):
                folder_path = os.path.join(bucket_path, folder_name)
                if os.path.isdir(folder_path):
                    all_albums.append(folder_path)

    total = len(all_albums)
    _progress(10, f"扫描到 {total} 个图集")

    db_rows = conn.execute("SELECT id, fingerprint, path FROM albums").fetchall()
    db_by_fp = {r[1]: dict(r) for r in db_rows}
    deleted = 0
    for r in db_rows:
        if not os.path.isdir(r[2]):
            conn.execute("DELETE FROM albums WHERE id=?", (r[0],))
            deleted += 1
    conn.commit()
    _progress(15, f"删除 {deleted} 条失效记录")

    updated = inserted = errors = 0
    for i, folder in enumerate(all_albums):
        pct = 15 + int(80 * (i + 1) / max(total, 1))
        name = os.path.basename(folder)
        try:
            info = _scan_single_album(folder)
            if not info: continue
            fp = info["fingerprint"]

            if fp in db_by_fp:
                rec = db_by_fp[fp]
                if os.path.normpath(rec["path"]) != os.path.normpath(folder):
                    conn.execute("UPDATE albums SET path=?, name=? WHERE fingerprint=?", (folder, name, fp))
                    updated += 1
                cover = album_thumb_path(folder, fp)
                if not os.path.exists(cover):
                    first_img = _find_first_image(folder)
                    if first_img: generate_album_thumb(first_img, cover)
                    if os.path.exists(cover):
                        conn.execute("UPDATE albums SET cover=? WHERE fingerprint=?", (cover, fp))
            else:
                from components.database.image import _gen_id
                aid = _gen_id()
                now = datetime.now().strftime("%Y-%m-%d %H:%M")
                cover = album_thumb_path(folder, fp)
                first_img = _find_first_image(folder)
                if first_img and not os.path.exists(cover):
                    generate_album_thumb(first_img, cover)
                cover_val = cover if os.path.exists(cover) else ""
                conn.execute(
                    "INSERT OR IGNORE INTO albums(id, name, path, fingerprint, image_count, file_size, cover, added_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (aid, name, folder, fp, info["image_count"], info.get("total_size", 0), cover_val, now))
                inserted += 1

            if (i + 1) % 100 == 0:
                conn.commit()
                _progress(pct, f"{i+1}/{total}")
        except Exception as e:
            _log.error("修复图集失败 %s: %s", name, e)
            errors += 1

    conn.commit(); conn.close()
    result = {"total": total, "updated": updated, "inserted": inserted, "deleted": deleted, "errors": errors}
    _progress(100, f"完成: 更新{updated} 新增{inserted} 删除{deleted} 错误{errors}")
    return result


def _find_first_image(folder: str) -> str:
    from components.config import IMAGE_EXT
    for fn in sorted(os.listdir(folder)):
        if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
            return os.path.join(folder, fn)
    return ""
