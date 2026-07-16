"""图集入库引擎 — 逐个文件夹处理

流程:
  ① 文件夹名校验
  ② 扫描统计
  ③ 展平子目录（图片全提最外层，删空目录）
  ④ 展平后重新统计
  ⑤ 库内查重（展平后的指纹）
  ⑥ 可选：判定 短/长 标签 (image_scale_tag)
  ⑦ 移动 → LIBRARY/bucket/ (assign_bucket)
  ⑧ 生成缩略图
  ⑨ 写入 albums 表 + 多对多标签
  ⑩ 备份 image.json
"""

import os, shutil, logging, sqlite3
from datetime import datetime

_log = logging.getLogger("album_ingest")

from components.image.scanner import _scan_single_album
from components.tagger import image_scale_tag, set_tags_for_album
from components.library import current_path, current_id
from components.storage import assign_bucket
from components.backup import dump_image


def ingest_albums(albums: list[dict], on_album=None) -> dict:
    if not albums:
        return {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "total": 0}

    library_root = current_path()
    total = len(albums)
    ok = dup = invalid = error = 0
    lid = current_id()

    _log.info("开始逐条入库 %d 个图集", total)

    for i, album in enumerate(albums):
        folder_path = album["path"]
        name = album["name"]
        tags = list(album.get("tags", []))
        done = i + 1

        # ── ① 文件夹名校验 ──
        if any(c in name for c in "#?&%"):
            invalid += 1
            if on_album:
                on_album(done, total, {"status": "invalid", "name": name,
                         "match": None, "error": "文件夹名含非法字符"})
            continue

        # ── ② 扫描统计 ──
        info = _scan_single_album(folder_path, name)
        if not info:
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": "无法扫描文件夹"})
            continue

        # ── ③ 展平：图片全部提到最外层 ──
        try:
            _flatten_folder(folder_path)
        except Exception as e:
            _log.warning("展平失败 %s: %s", name, e)

        # ── ④ 展平后重新统计 ──
        info2 = _scan_single_album(folder_path, name)
        if not info2:
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": "展平后扫描失败"})
            continue

        image_count = info2["image_count"]
        total_size = info2["total_size"]
        fingerprint = info2["fingerprint"]

        # ── ⑤ 库内查重（展平后的指纹）──
        from components.library import _db_path as _img_db_path
        conn = sqlite3.connect(_img_db_path("image"))
        dup_row = conn.execute(
            "SELECT name FROM albums WHERE fingerprint=?", (fingerprint,)).fetchone()
        conn.close()
        if dup_row:
            dup += 1
            if on_album:
                on_album(done, total, {"status": "dup", "name": name,
                         "match": dup_row[0], "error": "与库中已有图集重复"})
            continue

        # ── ⑥ 可选：补充 短/长 标签 ──
        # tags 保留用户传入的原始列表，不做强制 padding
        # 如果用户已传入 tags 且想自动补 短/长，可在此调用 image_scale_tag

        # ── ⑦ 移动到编号桶目录 ──
        image_base = os.path.join(library_root, "image") if library_root else ""
        bucket_dir = assign_bucket(image_base) if image_base else library_root
        new_path = os.path.join(bucket_dir, name)

        if os.path.exists(new_path):
            suffix = 1
            while os.path.exists(f"{new_path}_{suffix}"):
                suffix += 1
            new_path = f"{new_path}_{suffix}"

        try:
            os.makedirs(bucket_dir, exist_ok=True)
            if os.path.normpath(folder_path) != os.path.normpath(new_path):
                shutil.move(folder_path, new_path)
        except OSError as e:
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": f"移动失败: {e}"})
            continue

        # ── ⑧ 生成缩略图 ──
        from components.image.scanner import album_thumb_path, generate_album_thumb, generate_album_thumbs
        first = _find_first_image(new_path)
        thumb_dst = album_thumb_path(new_path, fingerprint)
        cover_val = ""
        if first and generate_album_thumb(first, thumb_dst):
            cover_val = thumb_dst
        # 批量生成所有图片缩略图
        thumb_ok, _ = generate_album_thumbs(new_path, width=480)
        _log.info("缩略图 %s: %d/%d", name, thumb_ok, image_count)

        # ── ⑨ 写入数据库（新 schema：无 tags/tag1~4 列，多对多标签）──
        try:
            conn = sqlite3.connect(_img_db_path("image"))
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute(
                "INSERT INTO albums(id, name, path, fingerprint, "
                "image_count, file_size, cover, added_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (_gen_id(), name, new_path, fingerprint,
                 image_count, total_size,
                 cover_val,
                 datetime.now().strftime("%Y-%m-%d %H:%M")))
            conn.commit()
            conn.close()

            # 多对多标签
            if tags:
                set_tags_for_album(fingerprint, tags)
        except Exception as e:
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": f"数据库写入失败: {e}"})
            continue

        ok += 1
        if on_album:
            on_album(done, total, {"status": "ok", "name": name,
                     "match": None, "error": None,
                     "tags": "/".join(tags) if tags else ""})

    # ── ⑩ 入库完成，备份到 image.json ──
    try:
        dump_image(lid)
    except Exception as e:
        _log.warning("image.json 备份失败: %s", e)

    result = {"ok": ok, "dup": dup, "invalid": invalid, "error": error, "total": total}
    _log.info("图集入库完成: 成功%d 重复%d 无效%d 错误%d / 共%d",
              ok, dup, invalid, error, total)
    return result


def _find_first_image(folder: str) -> str:
    from components.config import IMAGE_EXT
    for rp, _, fns in os.walk(folder):
        for fn in sorted(fns):
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                return os.path.join(rp, fn)
    return ""


def _flatten_folder(root: str):
    """将文件夹内所有子目录的图片提到最外层，删除空子目录。

    重名处理：先保留的保留原名，后到的加父目录前缀。
    """
    from components.config import IMAGE_EXT
    to_move = []
    for rp, _, fns in os.walk(root):
        if rp == root:
            continue
        for fn in sorted(fns):
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                src = os.path.join(rp, fn)
                dst = os.path.join(root, fn)
                to_move.append((src, dst))

    for src, dst in to_move:
        if not os.path.exists(dst):
            shutil.move(src, dst)
        else:
            parent = os.path.basename(os.path.dirname(src))
            name, ext = os.path.splitext(os.path.basename(src))
            alt = os.path.join(root, f"{parent}_{name}{ext}")
            if os.path.exists(alt):
                n = 1
                while os.path.exists(os.path.join(root, f"{parent}_{name}_{n}{ext}")):
                    n += 1
                alt = os.path.join(root, f"{parent}_{name}_{n}{ext}")
            shutil.move(src, alt)

    for rp, dirs, _ in os.walk(root, topdown=False):
        if rp == root:
            continue
        try:
            if not os.listdir(rp):
                os.rmdir(rp)
        except OSError:
            pass


def _gen_id() -> str:
    import random
    return f"a{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(0, 9999):04d}"
