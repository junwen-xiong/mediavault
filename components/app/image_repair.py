"""
图集库修复 — 以 DB 为准，遍历已有 albums 表逐图集校验 + 逐张图片（ImageFile 版），支持断点续扫。

流程:
  1. 删除 DB 中文件夹已不存在的图集（级联删 image_file）
  2. 清理库内重复 fingerprint
  3. 以 DB 为准：遍历 albums 表（不扫描发现新图集，inserted 恒为 0）
  4. 按图集目录同步 image_file（新增图片 / 标记缺失）
  5. 逐张检查: 原图存在→刷新元数据 / 缺失→标记 / 缩略图→补生成
  6. 补封面图（cover_image_id）

注: 新图集走正常入库流程，此处只修复已有记录。

断点: .repair_checkpoint.json 记录上次扫描位置，中断后可从断点继续。
"""

import os, json, logging
from datetime import datetime

_log = logging.getLogger("image_repair")

from components.database.session import get_session
from components.models import Album, ImageFile
from sqlmodel import select, func


def _checkpoint_path() -> str:
    from components.library import DATA_DIR, current_id
    return os.path.join(DATA_DIR, current_id(), ".repair_checkpoint.json")


def _load_checkpoint() -> dict:
    fp = _checkpoint_path()
    if os.path.exists(fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"index": 0, "total": 0, "all_dirs": [], "updated": 0,
            "inserted": 0, "deleted": 0, "dup_deleted": 0, "errors": 0}


def _save_checkpoint(state: dict):
    fp = _checkpoint_path()
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)


def _clear_checkpoint():
    fp = _checkpoint_path()
    if os.path.exists(fp):
        try:
            os.remove(fp)
        except OSError:
            pass


def repair_library(on_progress=None, resume: bool = True, options: dict = None) -> dict:
    """扫描桶目录修复图集库。

    Args:
        on_progress: (pct, msg) 回调
        resume: True=从断点续扫, False=全量重扫
        options: {"album_info","image_sync","cover","thumb"} 全部 bool，默认全开
    """
    opts = dict(options) if options else {}
    do_album_info = opts.get("album_info", True)
    do_image_sync = opts.get("image_sync", True)
    do_cover = opts.get("cover", True)
    do_thumb = opts.get("thumb", True)
    from components.library import current_path
    from components.image.scanner import (
        image_thumb_path, generate_webp_thumb,
    )
    from components.database.image import (
        update_one as album_update,
        sync_image_files,
        fix_cover,
    )

    library = current_path()
    if not library:
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0,
                "dup_deleted": 0, "errors": 0}

    image_dir = os.path.join(library, "image")

    def _progress(pct, msg):
        if on_progress:
            on_progress(pct, msg)

    # 加载断点
    cp = _load_checkpoint() if resume else {"index": 0, "total": 0, "all_dirs": [],
                                             "updated": 0, "inserted": 0, "deleted": 0,
                                             "dup_deleted": 0, "errors": 0}

    # ── 阶段1: 清理失效 + 去重（只在首次执行）──
    updated = cp.get("updated", 0)
    deleted = cp.get("deleted", 0)
    dup_deleted = cp.get("dup_deleted", 0)
    errors = cp.get("errors", 0)

    if cp["index"] == 0:
        _progress(3, "清理失效记录...")
        from components.models import ImageSeriesItem
        from components.database.image import _cleanup_album_files

        with get_session("image") as session:
            all_albums = session.exec(select(Album)).all()

            # 1. 删除文件夹不存在的图集（批量清理系列/image_file/缩略图）
            missing = [a for a in all_albums if not os.path.isdir(a.path)]
            alive = [a for a in all_albums if os.path.isdir(a.path)]
            if missing:
                missing_ids = [a.id for a in missing]
                # 批量清理系列关联（一次查询）
                sis = session.exec(
                    select(ImageSeriesItem).where(ImageSeriesItem.album_id.in_(missing_ids))
                ).all()
                for si in sis:
                    session.delete(si)
                # 批量删 image_file 记录（一次查询）
                imgs = session.exec(
                    select(ImageFile).where(ImageFile.album_id.in_(missing_ids))
                ).all()
                for img in imgs:
                    session.delete(img)
                # 逐图集清理文件 + 删记录
                for a in missing:
                    _cleanup_album_files(a)
                    session.delete(a)
                deleted += len(missing)
            session.commit()
            _progress(6, f"删除 {deleted} 条失效记录")

            # 2. 去重
            dup_stmt = (
                select(Album.fingerprint, func.count().label("cnt"))
                .group_by(Album.fingerprint)
                .having(func.count() > 1)
            )
            dup_fps = [r[0] for r in session.exec(dup_stmt).all()]

            dup_to_delete = []
            for fp_val in dup_fps:
                dup_albums = session.exec(
                    select(Album).where(Album.fingerprint == fp_val).order_by(Album.added_at)
                ).all()
                dup_albums.sort(key=lambda a: (not os.path.isdir(a.path), a.added_at or ""))
                keep = dup_albums[0]
                for a in dup_albums[1:]:
                    dup_to_delete.append(a)
            if dup_to_delete:
                dup_ids = [a.id for a in dup_to_delete]
                # 批量清理系列关联（一次查询）
                sis = session.exec(
                    select(ImageSeriesItem).where(ImageSeriesItem.album_id.in_(dup_ids))
                ).all()
                for si in sis:
                    session.delete(si)
                # 批量删 image_file 记录（一次查询）
                imgs = session.exec(
                    select(ImageFile).where(ImageFile.album_id.in_(dup_ids))
                ).all()
                for img in imgs:
                    session.delete(img)
                # 逐图集清理文件 + 删记录
                for a in dup_to_delete:
                    _cleanup_album_files(a)
                    session.delete(a)
                dup_deleted += len(dup_to_delete)
            session.commit()
            _progress(9, f"删除 {dup_deleted} 条库内重复")

            # 3. 以 DB 为准：收集需要处理的图集列表 → 转 dict 便于 checkpoint
            album_list = [{"id": a.id, "path": a.path} for a in alive]

        cp["all_dirs"] = album_list
        cp["total"] = len(album_list)
        _progress(12, f"待处理 {len(album_list)} 个图集")

    # ── 阶段2: 逐图集修复（以 DB albums 表为准）──
    start_index = cp["index"]

    # 断点续扫时从 DB 重建 album 列表
    if start_index > 0:
        _progress(12, f"从断点续扫: {start_index}/{cp['total']}")
        with get_session("image") as session:
            rows = session.exec(select(Album).order_by(Album.id)).all()
            album_list = [{"id": a.id, "path": a.path}
                          for a in rows if os.path.isdir(a.path)]
    else:
        # 首次运行: album_list 已在阶段1构建
        pass

    total = len(album_list)
    from components.image.scanner import scan_album_images

    for i in range(start_index, total):
        a_data = album_list[i]
        album_id = a_data["id"]
        folder = a_data["path"]
        pct = 16 + int(80 * (i + 1) / max(total, 1))
        name = os.path.basename(folder)

        try:
            # 文件夹不存在 → 跳过（阶段1已删，这里兜底）
            if not os.path.isdir(folder):
                errors += 1
                _save_checkpoint({"index": i + 1, "total": total,                                   "updated": updated, "inserted": 0,
                                  "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors})
                continue

            # 扫描文件夹 → 缺啥补啥
            info = scan_album_images(folder, name, skip_hash=True)
            if not info:
                _log.warning("[%d/%d] 扫描失败: %s", i + 1, total, name)
                errors += 1
                _save_checkpoint({"index": i + 1, "total": total,                                   "updated": updated, "inserted": 0,
                                  "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors})
                continue

            # 图集基础信息
            if do_album_info:
                album_update(album_id, image_count=info["image_count"],
                             file_size=info["total_size"], name=name)
                updated += 1

            # 图片明细同步 + 缩略图
            new_cnt = miss_cnt = thumb_ok = 0
            if do_image_sync or do_thumb:
                new_cnt, miss_cnt, thumb_ok = sync_image_files(
                    album_id, folder, info["images"],
                    do_sync=do_image_sync, do_thumb=do_thumb)

            # 封面图
            if do_cover:
                fix_cover(album_id, folder, info["images"])

            _log.info("[%d/%d] %s | %d张 新增%d 缺失%d 缩略图%d",
                      i + 1, total, name,
                      info["image_count"], new_cnt, miss_cnt, thumb_ok)

            _save_checkpoint({"index": i + 1, "total": total,                               "updated": updated, "inserted": 0,
                              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors})

            if (i + 1) % 50 == 0:
                _progress(pct, f"[{i+1}/{total}] 更新{updated} 新增图片{new_cnt} 缩略图{thumb_ok} 错误{errors}")

        except Exception as e:
            _log.error("修复图集失败 %s: %s", name, e)
            errors += 1
            _save_checkpoint({"index": i + 1, "total": total,                               "updated": updated, "inserted": 0,
                              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors})

    # 完成，清断点
    _clear_checkpoint()

    result = {"total": total, "updated": updated, "inserted": 0,
              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors}
    _progress(100, f"完成: 更新{updated} 删除{deleted} 去重{dup_deleted} 错误{errors}")
    return result
