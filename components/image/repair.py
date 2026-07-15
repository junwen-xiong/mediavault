"""图集库修复 — 扫描图集目录，反推标签，更新数据库

流程:
  1. 删除所有失效记录（文件夹已不在磁盘）
  2. 递归扫描 图集/ 目录，找出所有图集文件夹
  3. 从路径反推标签: 图集/喜欢/3D/漫画/短/a/[画集名] → ["喜欢","3D","漫画","短"]
  4. 计算 fingerprint，查 DB：存在 → UPDATE，不存在 → INSERT
  5. 生成封面缩略图

用法:
    from components.image.repair import repair_album_library
    result = repair_album_library(on_progress=lambda msg: print(msg))
"""

import os, json, logging, sqlite3
from datetime import datetime

_log = logging.getLogger("album_repair")

from components.library import current_path, DATA_DIR, current_id, next_shard
from components.video.scanner import _scan_single_album, generate_album_thumb, album_thumb_path
from components.tagger import image_scale_tag


def repair_album_library(on_progress=None) -> dict:
    """修复当前图集库。返回统计字典。"""
    lib_path = current_path()
    album_dir = os.path.join(lib_path, "图集")
    if not os.path.isdir(album_dir):
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0,
                "error": "图集目录不存在"}

    from components.library import _db_path
    conn = sqlite3.connect(_db_path("image"))
    conn.row_factory = sqlite3.Row
    deleted = updated = inserted = total = 0

    # ── 1. 删失效记录 ──
    if on_progress: on_progress("检查失效记录...")
    rows = conn.execute("SELECT id, path, cover FROM albums").fetchall()
    for r in rows:
        if not os.path.isdir(r["path"]):
            if r["cover"] and os.path.isfile(r["cover"]):
                try: os.remove(r["cover"])
                except OSError: pass
            conn.execute("DELETE FROM albums WHERE id=?", (r["id"],))
            deleted += 1
    conn.commit()

    # ── 2. 扫描图集目录 → 找出所有图集文件夹 ──
    if on_progress: on_progress(f"扫描 {album_dir}...")
    album_folders = _find_album_folders(album_dir)
    total = len(album_folders)

    for i, folder in enumerate(album_folders):
        name = os.path.basename(folder)

        # 路径反推标签：过滤掉分片字母(a/b/c)
        rel = os.path.relpath(folder, album_dir)
        parts = [p for p in rel.split(os.sep) if len(p) > 1]  # 跳过分片字母
        tags = parts[:4]
        while len(tags) < 4:
            tags.append("")

        if on_progress and i % 10 == 0:
            on_progress(f"处理 {i+1}/{total}: {name}")

        # 扫描统计
        info = _scan_single_album(folder, name)
        if not info:
            continue

        fp = info["fingerprint"]
        cnt = info["image_count"]
        sz = info["total_size"]

        # 封面
        thumb_dst = album_thumb_path(folder, tags)
        first_img = _find_first_image(folder)
        cover_val = ""
        if first_img and not os.path.exists(thumb_dst):
            if generate_album_thumb(first_img, thumb_dst):
                cover_val = thumb_dst
        elif os.path.exists(thumb_dst):
            cover_val = thumb_dst

        tj = json.dumps(tags, ensure_ascii=False)

        existing = conn.execute(
            "SELECT id FROM albums WHERE fingerprint=?", (fp,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE albums SET path=?,name=?,tags=?,tag1=?,tag2=?,tag3=?,tag4=?,"
                "cover=?,image_count=?,file_size=? WHERE fingerprint=?",
                (folder, name, tj,
                 tags[0], tags[1], tags[2], tags[3],
                 cover_val, cnt, sz, fp))
            updated += 1
        else:
            aid = f"a{datetime.now().strftime('%Y%m%d%H%M%S')}{i:04d}"
            try:
                conn.execute(
                    "INSERT INTO albums(id,name,path,fingerprint,image_count,file_size,"
                    "tags,tag1,tag2,tag3,tag4,cover,added_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (aid, name, folder, fp, cnt, sz, tj,
                     tags[0], tags[1], tags[2], tags[3],
                     cover_val, datetime.now().strftime("%Y-%m-%d %H:%M")))
                inserted += 1
            except Exception:
                pass

        if i % 50 == 0:
            conn.commit()

    conn.commit()
    conn.close()
    result = {"total": total, "updated": updated, "inserted": inserted, "deleted": deleted}
    _log.info("图集修复完成: %s", result)
    return result


def _find_album_folders(root: str) -> list[str]:
    """扫描图集目录，找出所有图集文件夹（跳过分片目录和空目录）。

    图集目录结构: 图集/tag1/tag2/tag3/tag4/a/[图集名]/
    分片目录 a/b/c 是单字母 → len>1 跳过
    """
    result = []
    for dp, dirs, _ in os.walk(root):
        # 检查当前目录是否是一个图集文件夹（直接包含图片）
        has_images = False
        for fn in os.listdir(dp):
            fp = os.path.join(dp, fn)
            if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in _IMAGE_EXT():
                has_images = True
                break
        if has_images:
            result.append(dp)
            dirs.clear()  # 不再深入子目录
        else:
            # 只进入非分片目录
            dirs[:] = [d for d in dirs if len(d) > 1]
    return result


def _find_first_image(folder: str) -> str:
    from components.config import IMAGE_EXT
    for fn in sorted(os.listdir(folder)):
        fp = os.path.join(folder, fn)
        if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in IMAGE_EXT:
            return fp
    return ""


def _IMAGE_EXT():
    from components.config import IMAGE_EXT
    return IMAGE_EXT
