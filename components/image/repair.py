"""
图集库修复 v3 — 扫描桶目录，按fingerprint匹配更新路径 / 清理库内重复

流程:
  1. 删除 DB 中文件夹已不存在的记录
  2. 查找并清理库内重复记录（同 fingerprint 保留文件夹存在的最早那条）
  3. 扫描 {library}/image/1/, 2/, 3/... 桶目录
  4. 计算每个图集文件夹的 fingerprint
  5. DB 查 fingerprint → 存在则更新 path，不存在则 INSERT
  6. 同步生成封面缩略图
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
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0,
                "dup_deleted": 0, "errors": 0}

    image_dir = os.path.join(library, "image")
    conn = _connect()

    def _progress(pct, msg):
        if on_progress: on_progress(pct, msg)

    _progress(3, "清理失效记录...")

    # 1. 删除失效记录
    db_rows = conn.execute("SELECT id, fingerprint, path, added_at FROM albums").fetchall()
    db_by_fp = {}
    deleted = 0
    for r in db_rows:
        if not os.path.isdir(r[2]):
            conn.execute("DELETE FROM albums WHERE id=?", (r[0],))
            deleted += 1
        else:
            db_by_fp[r[1]] = dict(r)
    conn.commit()
    _progress(6, f"删除 {deleted} 条失效记录")

    # 2. 查找并清理库内重复 fingerprint
    dup_deleted = 0
    dup_rows = conn.execute(
        "SELECT id, fingerprint, path, added_at FROM albums WHERE fingerprint IN "
        "(SELECT fingerprint FROM albums GROUP BY fingerprint HAVING COUNT(*) > 1)"
    ).fetchall()

    if dup_rows:
        fp_map: dict[str, list[dict]] = {}
        for r in dup_rows:
            fp_map.setdefault(r[1], []).append(dict(r))

        for fp_val, rows in fp_map.items():
            rows.sort(key=lambda r: (not os.path.isdir(r["path"]), r["added_at"] or ""))
            keep = rows[0]
            for r in rows[1:]:
                conn.execute("DELETE FROM albums WHERE id=?", (r["id"],))
                dup_deleted += 1
                _log.info("删除库内重复: fp=%s path=%s (保留: %s)",
                          fp_val, r["path"], keep["path"])

        conn.commit()
        _progress(9, f"删除 {dup_deleted} 条库内重复记录")
        db_rows = conn.execute("SELECT id, fingerprint, path FROM albums").fetchall()
        db_by_fp = {r[1]: dict(r) for r in db_rows}

    _progress(10, "扫描桶目录...")

    # 3. 收集所有桶目录下的图集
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
    _progress(12, f"扫描到 {total} 个图集")

    updated = inserted = errors = 0
    for i, folder in enumerate(all_albums):
        pct = 16 + int(80 * (i + 1) / max(total, 1))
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
    result = {"total": total, "updated": updated, "inserted": inserted,
              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors}
    _progress(100, f"完成: 更新{updated} 新增{inserted} 删除{deleted} 去重{dup_deleted} 错误{errors}")
    return result


def _find_first_image(folder: str) -> str:
    from components.config import IMAGE_EXT
    for fn in sorted(os.listdir(folder)):
        if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
            return os.path.join(folder, fn)
    return ""
