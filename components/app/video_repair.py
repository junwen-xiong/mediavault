"""
库修复 v3 — 扫描桶目录，按MD5匹配更新路径 / 发现新文件入库 / 清理库内重复（SQLModel 版）
支持断点续扫。
"""

import os, json, logging
from datetime import datetime

_log = logging.getLogger("video_repair")


def _vcp_path() -> str:
    from components.library import DATA_DIR, current_id
    return os.path.join(DATA_DIR, current_id(), ".video_repair_checkpoint.json")


def _load_vcp() -> dict:
    fp = _vcp_path()
    if os.path.exists(fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"index": 0, "total": 0, "all_files": [], "updated": 0,
            "inserted": 0, "deleted": 0, "dup_deleted": 0, "errors": 0}


def _save_vcp(state: dict):
    fp = _vcp_path(); tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)


def _clear_vcp():
    fp = _vcp_path()
    if os.path.exists(fp):
        try: os.remove(fp)
        except OSError: pass


def repair_library(on_progress=None, resume: bool = True, options: dict = None) -> dict:
    """扫描桶目录修复视频库。

    Args:
        on_progress: (pct, msg) 回调
        resume: True=从断点续扫, False=全量重扫
        options: {"path","hash","codec","tags","thumb","hls"} 全部 bool，默认全开(hls 默认关)
    """
    opts = dict(options) if options else {}
    do_path = opts.get("path", True)
    do_hash = opts.get("hash", True)
    do_codec = opts.get("codec", True)
    do_tags = opts.get("tags", True)
    do_thumb = opts.get("thumb", True)
    do_hls = opts.get("hls", False)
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

    cp = _load_vcp() if resume else {"index": 0, "total": 0, "all_files": [],
                                      "updated": 0, "inserted": 0, "deleted": 0,
                                      "dup_deleted": 0, "errors": 0}
    updated = cp.get("updated", 0); inserted = cp.get("inserted", 0)
    deleted = cp.get("deleted", 0); dup_deleted = cp.get("dup_deleted", 0)
    errors = cp.get("errors", 0)

    # ── 阶段1: 清理 + 扫描（仅首次）──
    if cp["index"] == 0:
        _progress(3, "清理失效记录...")
        from components.models import VideoSeriesItem
        from components.database.video import _cleanup_video_files

        with get_session("video") as session:
            all_videos = session.exec(select(Video)).all()

            # 1. 删除失效记录（文件已不存在 → 只清理 DB 残留和附属文件）
            missing = [v for v in all_videos if not os.path.exists(v.path)]
            if missing:
                missing_ids = [v.id for v in missing]
                # 批量清理系列关联（一次查询，避免 N+1）
                sis = session.exec(
                    select(VideoSeriesItem).where(VideoSeriesItem.video_id.in_(missing_ids))
                ).all()
                for si in sis:
                    session.delete(si)
                # 逐视频清理文件 + 删记录
                for v in missing:
                    _cleanup_video_files(v)
                    session.delete(v)
                deleted += len(missing)
            db_by_md5 = {v.md5: v for v in all_videos if os.path.exists(v.path)}
            session.commit()
            _progress(6, f"删除 {deleted} 条失效记录")

            # 2. 清理库内重复 MD5
            dup_stmt = (
                select(Video.md5, func.count().label("cnt"))
                .group_by(Video.md5)
                .having(func.count() > 1)
            )
            dup_md5s = [r[0] for r in session.exec(dup_stmt).all()]

            dup_to_delete = []
            for md5_val in dup_md5s:
                dup_videos = session.exec(
                    select(Video).where(Video.md5 == md5_val).order_by(Video.added_at)
                ).all()
                dup_videos.sort(key=lambda v: (not os.path.exists(v.path), v.added_at or ""))
                keep = dup_videos[0]
                for v in dup_videos[1:]:
                    dup_to_delete.append(v)
                    _log.info("删除库内重复: md5=%s path=%s (保留: %s)",
                              md5_val, v.path, keep.path)
            if dup_to_delete:
                dup_ids = [v.id for v in dup_to_delete]
                # 批量清理系列关联（一次查询）
                sis = session.exec(
                    select(VideoSeriesItem).where(VideoSeriesItem.video_id.in_(dup_ids))
                ).all()
                for si in sis:
                    session.delete(si)
                # 逐视频清理文件 + 删记录
                for v in dup_to_delete:
                    _cleanup_video_files(v)
                    session.delete(v)
                dup_deleted += len(dup_to_delete)
            session.commit()
            _progress(9, f"删除 {dup_deleted} 条库内重复记录")

            # Reload after dedup
            all_videos = session.exec(select(Video)).all()
            db_by_md5 = {v.md5: v for v in all_videos if os.path.exists(v.path)}

        # 扫描桶目录文件列表
        all_files = []
        if os.path.isdir(video_dir):
            for name in sorted(os.listdir(video_dir)):
                bucket_path = os.path.join(video_dir, name)
                if not os.path.isdir(bucket_path):
                    continue
                for fn in sorted(os.listdir(bucket_path)):
                    fp = os.path.join(bucket_path, fn)
                    if os.path.isfile(fp):
                        all_files.append(fp)

        cp["all_files"] = all_files
        cp["total"] = len(all_files)
        _progress(12, f"扫描到 {len(all_files)} 个文件")

    # ── 阶段2: 逐文件处理（从断点继续）──
    start_index = cp["index"]

    if start_index > 0:
        _progress(12, f"从断点续扫: {start_index}/{cp['total']}")
        # 重建文件列表
        all_files = []
        if os.path.isdir(video_dir):
            for name in sorted(os.listdir(video_dir)):
                bucket_path = os.path.join(video_dir, name)
                if not os.path.isdir(bucket_path):
                    continue
                for fn in sorted(os.listdir(bucket_path)):
                    fp = os.path.join(bucket_path, fn)
                    if os.path.isfile(fp):
                        all_files.append(fp)
        with get_session("video") as session:
            all_videos = session.exec(select(Video)).all()
            db_by_md5 = {v.md5: v for v in all_videos if os.path.exists(v.path)}

    total = len(all_files)
    for i in range(start_index, total):
        fp = all_files[i]
        pct = 15 + int(80 * (i + 1) / max(total, 1))
        fn = os.path.basename(fp)

        try:
            md5_val = file_hash(fp)
            if not md5_val:
                errors += 1
                continue

            if md5_val in db_by_md5:
                v = db_by_md5[md5_val]

                # 路径更新
                if do_path and os.path.normpath(v.path) != os.path.normpath(fp):
                    update_one(v.id, path=fp)
                    updated += 1

                # 基础字段 (MD5/size/duration)
                if do_hash:
                    changed = {}
                    if not v.md5:
                        changed["md5"] = md5_val
                    if not v.quick_hash:
                        from components.hashing import quick_hash
                        qh = quick_hash(fp)
                        if qh:
                            changed["quick_hash"] = qh
                    if not v.file_size:
                        changed["file_size"] = os.path.getsize(fp)
                    if not v.duration_min:
                        from components.video.scanner import get_video_duration
                        dur = get_video_duration(fp)
                        if dur:
                            changed["duration_min"] = dur
                    if changed:
                        update_one(v.id, **changed)

                # 编码信息 + 标签（共享一次 probe）
                _prob_info = None
                need_codec = do_codec and (not v.vcodec or not v.acodec or not v.width or not v.bitrate)
                need_tags = do_tags
                if need_codec or need_tags:
                    try:
                        from components.transcode import probe
                        from components.database.video import _resolution_tag
                        from components.tagger import set_tags_for_video, get_tags_for_video
                        info = probe(fp)
                        _prob_info = info
                        if info:
                            if need_codec:
                                update_one(v.id,
                                           vcodec=info.get("vcodec", v.vcodec),
                                           acodec=info.get("acodec", v.acodec),
                                           width=info.get("width", v.width),
                                           height=info.get("height", v.height),
                                           bitrate=info.get("bitrate", v.bitrate),
                                           has_audio=info.get("has_audio", v.has_audio),
                                           has_subtitle=info.get("has_subtitle", 0),
                                           rotate=info.get("rotate", v.rotate or 0),
                                           video_stream_count=info.get("video_stream_count", 1),
                                           audio_stream_count=info.get("audio_stream_count", 1),
                                           subtitle_stream_count=info.get("subtitle_stream_count", 0))
                            if need_tags:
                                existing = [t["name"] for t in get_tags_for_video(md5_val)]
                                changed = False
                                for c in (info.get("vcodec", ""), info.get("acodec", "")):
                                    if c and c not in existing:
                                        existing.append(c); changed = True
                                res_tag = _resolution_tag(info.get("width", 0), info.get("height", 0))
                                if res_tag and res_tag not in existing:
                                    existing.append(res_tag); changed = True
                                if not info.get("has_audio") and "无音频" not in existing:
                                    existing.append("无音频"); changed = True
                                if info.get("rotate") and str(info["rotate"]) not in existing:
                                    existing.append(f"旋转{info['rotate']}度"); changed = True
                                if info.get("audio_stream_count", 1) > 1 and "多音轨" not in existing:
                                    existing.append("多音轨"); changed = True
                                if info.get("has_subtitle") and "内嵌字幕" not in existing:
                                    existing.append("内嵌字幕"); changed = True
                                if changed:
                                    set_tags_for_video(md5_val, existing, tag_type="technical")
                    except Exception:
                        pass

                # HLS切片+转码 — 走 ensure_hls 保证兼容→直接切，不兼容→转码→切→删mp4
                if do_hls:
                    from components.database.video import ensure_hls
                    ensure_hls(v.id, fp, _prob_info)

                # 缩略图
                if do_thumb:
                    thumb = thumb_path_for(md5_val, fn, fp)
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

                # 缩略图（仅当 thumb=True）
                thumb_val = ""
                if do_thumb:
                    thumb = thumb_path_for(md5_val, fn, fp)
                    capture_thumb(fp, thumb)
                    thumb_val = thumb if os.path.exists(thumb) else ""

                result = add_one(
                    path=fp, md5_val=md5_val, id=vid,
                    file_size=file_size, duration_min=dur,
                    thumb=thumb_val,
                )
                if result:
                    inserted += 1
                    # 新文件补编码/标签（共享 probe）
                    _prob_info = None
                    if do_codec or do_tags:
                        try:
                            from components.transcode import probe
                            from components.database.video import _resolution_tag
                            from components.tagger import set_tags_for_video, get_tags_for_video
                            info = probe(fp)
                            _prob_info = info
                            if info:
                                if do_codec:
                                    update_one(vid,
                                               vcodec=info.get("vcodec", ""),
                                               acodec=info.get("acodec", ""),
                                               width=info.get("width", 0),
                                               height=info.get("height", 0),
                                               bitrate=info.get("bitrate", 0),
                                               has_audio=info.get("has_audio", 1),
                                               has_subtitle=info.get("has_subtitle", 0),
                                               rotate=info.get("rotate", 0),
                                               video_stream_count=info.get("video_stream_count", 1),
                                               audio_stream_count=info.get("audio_stream_count", 1),
                                               subtitle_stream_count=info.get("subtitle_stream_count", 0))
                                if do_tags:
                                    existing = [t["name"] for t in get_tags_for_video(md5_val)]
                                    for c in (info.get("vcodec", ""), info.get("acodec", "")):
                                        if c and c not in existing:
                                            existing.append(c)
                                    res_tag = _resolution_tag(info.get("width", 0), info.get("height", 0))
                                    if res_tag and res_tag not in existing:
                                        existing.append(res_tag)
                                    if not info.get("has_audio") and "无音频" not in existing:
                                        existing.append("无音频")
                                    if info.get("rotate") and str(info["rotate"]) not in existing:
                                        existing.append(f"旋转{info['rotate']}度")
                                    if info.get("audio_stream_count", 1) > 1 and "多音轨" not in existing:
                                        existing.append("多音轨")
                                    if info.get("has_subtitle") and "内嵌字幕" not in existing:
                                        existing.append("内嵌字幕")
                                    set_tags_for_video(md5_val, existing, tag_type="technical")
                        except Exception:
                            pass

                    if do_hls:
                        from components.database.video import ensure_hls
                        ensure_hls(vid, fp, _prob_info)

            # 断点: 每文件处理完写入
            _save_vcp({"index": i + 1, "total": total,                         "updated": updated, "inserted": inserted,
                        "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors})

            if (i + 1) % 200 == 0:
                _progress(pct, f"{i+1}/{total}")

        except Exception as e:
            _log.error("修复失败 %s: %s", fn, e)
            errors += 1

    _clear_vcp()
    result = {"total": total, "updated": updated, "inserted": inserted,
              "deleted": deleted, "dup_deleted": dup_deleted, "errors": errors}
    _log.info("修复完成: %s", result)
    _progress(100, f"完成: 更新{updated} 新增{inserted} 删除{deleted} 去重{dup_deleted} 错误{errors}")
    return result
