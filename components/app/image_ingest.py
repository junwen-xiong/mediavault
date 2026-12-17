"""
图集入库引擎 — 新流程（ImageFile 明细版）

流程:
  ① 文件夹名校验
  ② 扫描 → 逐张 hash + 宽高 + EXIF方向
  ③ 展平子目录
  ④ 指纹查重 (get_by_fingerprint) → 重复报 dup
  ⑤ 全局查重 (image_file.file_hash)
  ⑥ 移动文件夹到 HDD 桶目录（先移动，后落库）
  ⑦ 落库: INSERT album + INSERT image_file × N
  ⑧ 生成封面 + 逐张 WebP 缩略图 → SSD
  ⑨ 写入标签
  ⑩ 备份 image.json
"""

import logging
import os
import shutil

from components.backup import dump_image
from components.database.image import (
    add_images_batch,
    find_dup_details,
    find_duplicate_hashes,
    get_album_images,
    get_by_fingerprint,
    update_one,
    update_thumb,
)
from components.database.image import (
    add_one as album_add,
)
from components.image.scanner import generate_webp_thumb, image_thumb_path, scan_album_images
from components.library import current_id, current_path
from components.storage import assign_bucket
from components.tagger import set_tags_for_album

_log = logging.getLogger("album_ingest")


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

        # ── ② 扫描（含逐张 hash/宽高/方向）──
        info = scan_album_images(folder_path, name)
        if not info:
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": "无法扫描文件夹"})
            continue

        image_count = info["image_count"]
        total_size = info["total_size"]
        fingerprint = info["fingerprint"]
        images = info["images"]

        # ── ③ 展平（移动子目录图片到最外层）──
        try:
            _flatten_folder(folder_path)
        except Exception as e:
            _log.warning("展平失败 %s: %s", name, e)

        # ── ④ 展平后重新扫描 ──
        info2 = scan_album_images(folder_path, name)
        if not info2:
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": "展平后扫描失败"})
            continue

        image_count = info2["image_count"]
        total_size = info2["total_size"]
        fingerprint = info2["fingerprint"]
        images = info2["images"]
        images.sort(key=lambda x: x["filename"])

        # ── ⑤ 指纹查重（整本图集去重，避免靠 DB UNIQUE 兜底报 error）──
        existing = get_by_fingerprint(fingerprint)
        if existing:
            dup += 1
            if on_album:
                on_album(done, total, {"status": "dup", "name": name,
                         "match": existing.get("name", ""),
                         "error": "与库中已有图集内容相同（指纹一致）"})
            continue

        # ── ⑥ 全局查重（按 file_hash）──
        dup_details = []
        hashes = [img["file_hash"] for img in images if img["file_hash"]]
        if hashes:
            existing_hashes = find_duplicate_hashes(hashes)
            if existing_hashes:
                # 分离重复图，获取详情供 Qt 弹窗
                dup_imgs = [img for img in images if img["file_hash"] in existing_hashes]
                images = [img for img in images if img["file_hash"] not in existing_hashes]
                # 查重复图归属
                dup_hashes_only = [img["file_hash"] for img in dup_imgs if img["file_hash"]]
                dup_details = find_dup_details(dup_hashes_only)
                for d in dup_details:
                    for di in dup_imgs:
                        if di["file_hash"] == d["file_hash"]:
                            d["source_path"] = di["path"]
                            d["source_name"] = di["filename"]
                            d["source_hash"] = di["file_hash"]
                            break

        if not images:
            dup += 1
            if on_album:
                on_album(done, total, {"status": "dup", "name": name,
                         "match": f"全部{len(dup_details)}张重复",
                         "error": "所有图片均与库中已有图片重复",
                         "dup_details": dup_details})
            continue

        # ── ⑦ 移动文件夹到 HDD 桶目录（先移动，后落库）──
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

        # ── ⑧ 落库: INSERT album + image_file 批量 ──
        aid = album_add(
            path=new_path, name=name, fingerprint=fingerprint,
            image_count=image_count, file_size=total_size,
            cover="",
        )
        if aid is None:
            # 指纹预查重已挡掉绝大多数重复；此处仅剩极低概率竞态
            # → 回移文件夹到原位置，避免移动成功但库中无记录的脏数据
            try:
                if (os.path.normpath(new_path) != os.path.normpath(folder_path)
                        and os.path.exists(new_path)):
                    shutil.move(new_path, folder_path)
            except OSError as e2:
                _log.error("图集落库失败后回移文件夹失败: %s", e2)
            error += 1
            if on_album:
                on_album(done, total, {"status": "error", "name": name,
                         "match": None, "error": "图集写入失败"})
            continue

        add_images_batch(aid, images)

        # ── ⑨ 封面缩略图（仅生成第一张，其余标记待生成）──
        album_images = get_album_images(aid)
        cover_id = None

        for img in album_images:
            if not img["file_hash"]:
                continue
            thumb_path = image_thumb_path(aid, img["sort_order"])
            if os.path.exists(thumb_path):
                update_thumb(img["id"], thumb_path, 1)
                if cover_id is None:
                    cover_id = img["id"]
            elif cover_id is None:
                src = os.path.join(new_path, img["filename"])
                if os.path.exists(src) and generate_webp_thumb(src, thumb_path):
                    update_thumb(img["id"], thumb_path, 1)
                    cover_id = img["id"]
            # 其余: thumb_status=0 由修复流程异步补

        if cover_id:
            update_one(aid, cover_image_id=cover_id)

        # ── ⑩ 标签 ──
        if tags:
            set_tags_for_album(fingerprint, tags)

        # 补上新的图集信息到 dup_details
        for d in dup_details:
            d["new_album_id"] = aid
            d["new_album_path"] = new_path

        ok += 1
        if on_album:
            msg = {"status": "ok", "name": name,
                   "match": None, "error": None,
                   "tags": "/".join(tags) if tags else ""}
            if dup_details:
                msg["dup_details"] = dup_details
                msg["match"] = f"跳过{len(dup_details)}张重复"
            on_album(done, total, msg)

    # ── ⑪ 备份 ──
    try:
        dump_image(lid)
    except Exception as e:
        _log.warning("image.json 备份失败: %s", e)

    result = {"ok": ok, "dup": dup, "invalid": invalid, "error": error, "total": total}
    _log.info("图集入库完成: 成功%d 重复%d 无效%d 错误%d / 共%d",
              ok, dup, invalid, error, total)
    return result


def _flatten_folder(root: str):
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
            n, ext = os.path.splitext(os.path.basename(src))
            alt = os.path.join(root, f"{parent}_{n}{ext}")
            if os.path.exists(alt):
                c = 1
                while os.path.exists(os.path.join(root, f"{parent}_{n}_{c}{ext}")):
                    c += 1
                alt = os.path.join(root, f"{parent}_{n}_{c}{ext}")
            shutil.move(src, alt)

    for rp, _dirs, _ in os.walk(root, topdown=False):
        if rp == root:
            continue
        try:
            if not os.listdir(rp):
                os.rmdir(rp)
        except OSError:
            pass
