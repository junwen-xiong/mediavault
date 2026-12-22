"""
入库引擎 — 逐条处理，每步有明确反馈

逐条流程（每条视频依次执行）:
  ① 文件名校验（含 #?&% 跳过）
  ② 计算 file_hash + quick_hash
  ③ 查 DB: hashes_exist() → 重复则报告「与 xxx.mp4 重复」→ 跳过
  ④ 批内查重: 同批次已处理过的 hash → 重复则报告 → 跳过
  ⑤ capture_thumb() 截图（10% 位置）
  ⑥ get_video_duration() 时长检测 → tag4 判定
  ⑦ shutil.move() 迁移到 LIBRARY/视频/tag1/tag2/tag3/
  ⑧ add_one() 单条写入数据库
  ⑨ probe 编码探测 → 写字段 + 编码/分辨率标签
  ⑩ ensure_hls() 入库即切片（兼容直接切，不兼容先转码再切）
  ⑪ 回调报告: ✅ 成功 / ⚠ 重复(与xxx) / ❌ 失败(原因)

用法:
    from components.app import ingest_files

    def on_file(done, total, info):
        # info = {"status":"ok"|"dup"|"invalid"|"error",
        #         "filename":"xxx.mp4", "match":"...", "error":"..."}
        print(f"[{done}/{total}] {info['filename']}: {info['status']}")

    result = ingest_files(files, on_file=on_file)
    # result = {"ok":6, "dup":3, "invalid":1, "error":0, "moved":6, "total":10}
"""
import logging
import os
import shutil

from components.backup import dump_video
from components.database.session import get_session
from components.database.video import add_one, hashes_exist, update_one
from components.hashing import file_hash, quick_hash
from components.storage import assign_bucket
from components.tagger import set_tags_for_video
from components.video.scanner import capture_thumb, check_video_valid, get_video_duration, thumb_path_for

_log = logging.getLogger("ingest")


def ingest_files(
    files: list[dict],
    on_file=None,
) -> dict:
    """逐条入库文件。每条依次执行 hash→查重→截图→时长→移动→入库。

    Args:
        files: [{"path": "D:/v.mp4", "tags": ["喜欢","3D","AI制作"]}, ...]
        on_file: 逐条回调 (done, total, info)
                 info = {"status": "ok"|"dup"|"invalid"|"error",
                         "filename": str, "match": str|None, "error": str|None}

    Returns:
        {"ok": N, "dup": N, "invalid": N, "error": N, "moved": N, "total": N}
    """
    if not files:
        return {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "moved": 0, "total": 0}

    from components.library import current_path
    library = current_path()
    total = len(files)
    seen_hashes: dict[str, str] = {}  # hash → filename（批内去重用）
    ok = dup = invalid = error = moved = 0

    _log.info("开始逐条入库 %d 个文件", total)

    for i, f in enumerate(files):
        fp = f["path"]
        fn = os.path.basename(fp)
        tags = list(f.get("tags", []))
        done = i + 1

        # ── ① 文件名校验 ──
        if any(c in fn for c in "#?&%"):
            _log.warning("[%d/%d] 跳过(非法文件名): %s", done, total, fn)
            invalid += 1
            if on_file:
                on_file(done, total, {"status": "invalid", "filename": fn,
                        "match": None, "error": "文件名含非法字符 #?&%"})
            continue

        # ── ①b 视频有效性校验（阻止损坏文件入库）──
        valid, err_msg = check_video_valid(fp)
        if not valid:
            _log.warning("[%d/%d] 跳过(损坏): %s — %s", done, total, fn, err_msg)
            invalid += 1
            if on_file:
                on_file(done, total, {"status": "invalid", "filename": fn,
                        "match": None, "error": f"视频损坏: {err_msg}"})
            continue

        # ── ② 哈希（优先用扫描时预计算的）──
        fh = f.get("md5", "") or file_hash(fp)
        qh = f.get("qh", "") or quick_hash(fp)
        if not fh:
            _log.error("[%d/%d] 哈希失败: %s", done, total, fn)
            error += 1
            if on_file:
                on_file(done, total, {"status": "error", "filename": fn,
                        "match": None, "error": "文件哈希计算失败"})
            continue
        # ── ③ 库内查重 ──
        db_existing = hashes_exist([fh])
        if db_existing:
            # 查出库中哪条记录与之重复
            dup_info = _find_dup_info(fh)
            _log.warning("[%d/%d] 重复(库内): %s ←→ %s", done, total, fn, dup_info)
            dup += 1
            if on_file:
                on_file(done, total, {"status": "dup", "filename": fn,
                        "match": dup_info, "error": "与库中已有文件重复"})
            continue

        # ── ④ 批内查重 ──
        if fh in seen_hashes:
            dup_name = seen_hashes[fh]
            _log.warning("[%d/%d] 重复(批内): %s ←→ %s", done, total, fn, dup_name)
            dup += 1
            if on_file:
                on_file(done, total, {"status": "dup", "filename": fn,
                        "match": dup_name, "error": "与同批次文件重复"})
            continue
        seen_hashes[fh] = fn

        # ── ⑤ 时长 + 横竖屏 ──
        dur = get_video_duration(fp)
        from components.video.scanner import get_video_resolution
        w, h = get_video_resolution(fp)
        if w > 0 and h > 0:
            orientation = "横屏" if w >= h else "竖屏"
            if orientation not in tags:
                tags.append(orientation)

        # ── ⑥ 迁移到桶目录 ──
        video_base = os.path.join(library, "video") if library else ""
        bucket_dir = assign_bucket(video_base) if video_base else None
        new_path = fp
        if bucket_dir:
            fn_noext, ext = os.path.splitext(fn)
            dst = os.path.join(bucket_dir, fn)
            try:
                if os.path.exists(dst):
                    dst = os.path.join(bucket_dir, f"{fn_noext}_副本{ext}")
                if os.path.normpath(fp) != os.path.normpath(dst):
                    shutil.move(fp, dst)
                new_path = dst
                moved += 1
            except OSError as e:
                _log.error("[%d/%d] 移动失败: %s → %s: %s", done, total, fp, dst, e)
                error += 1
                if on_file:
                    on_file(done, total, {"status": "error", "filename": fn,
                            "match": None, "error": f"文件移动失败: {e}"})
                continue

        # ── ⑦ 缩略图（优先用预览时生成的临时图）──
        tp = thumb_path_for(fh, fn, f.get("path", ""))
        existing_thumb = f.get("thumb", "")
        if existing_thumb and os.path.exists(existing_thumb) and not os.path.exists(tp):
            os.makedirs(os.path.dirname(tp), exist_ok=True)
            shutil.move(existing_thumb, tp)
        if not os.path.exists(tp):
            capture_thumb(new_path, tp)
        thumb_val = tp if os.path.exists(tp) else ""

        # ── ⑧ 写入数据库 ──
        try:
            sz = os.path.getsize(new_path)
        except OSError:
            sz = 0

        vid = add_one(
            path=new_path, md5_val=fh, quick_hash=qh,
            file_size=sz, duration_min=dur, thumb=thumb_val,
            width=w, height=h,
        )
        if vid is None:
            _log.warning("[%d/%d] 入库失败(重复): %s", done, total, fn)
            dup += 1
            if on_file:
                on_file(done, total, {"status": "dup", "filename": fn,
                        "match": "DB UNIQUE约束", "error": "写入时发现重复"})
            continue

        # 写入标签
        set_tags_for_video(fh, tags)

        # ── ⑧½ 编码探测 → 写字段 + 追加为标签 ──
        info = None
        try:
            from components.database.video import _resolution_tag
            from components.transcode import probe
            info = probe(new_path)
            if info:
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
                # 编码 + 分辨率 + 特征标签
                for c in (info.get("vcodec", ""), info.get("acodec", "")):
                    if c and c not in tags:
                        tags.append(c)
                res_tag = _resolution_tag(info.get("width", 0), info.get("height", 0))
                if res_tag and res_tag not in tags:
                    tags.append(res_tag)
                if not info.get("has_audio") and "无音频" not in tags:
                    tags.append("无音频")
                if info.get("rotate") and str(info["rotate"]) not in tags:
                    tags.append(f"旋转{info['rotate']}度")
                if info.get("audio_stream_count", 1) > 1 and "多音轨" not in tags:
                    tags.append("多音轨")
                if info.get("has_subtitle") and "内嵌字幕" not in tags:
                    tags.append("内嵌字幕")
                set_tags_for_video(fh, tags, tag_type="technical")
        except Exception:
            pass  # ffprobe 不可用也不影响入库

        # ── ⑧¾ HLS 切片（入库即切片，播放不再依赖临时切片）──
        # 复用上一步的 probe 结果，避免重复探测。
        # ensure_hls: H.264 兼容 → 直接切片；HEVC 等不兼容 → 转码后切片。
        hls_ok = False
        hls_err = ""
        try:
            from components.database.video import ensure_hls
            hls = ensure_hls(vid, new_path, info)
            hls_ok = bool(hls.get("ok"))
            if not hls_ok:
                hls_err = "、".join(hls.get("errors") or ["未知原因"])
        except Exception as e:
            hls_err = str(e)
        if not hls_ok:
            _log.warning("[%d/%d] HLS切片失败: %s — %s", done, total, fn, hls_err)

        # ── ⑨ 成功 ──
        ok += 1
        tag_path = "/".join(tags)
        if not hls_ok:
            tag_path += f"  ⚠HLS未切片({hls_err})"
        _log.info("[%d/%d] ✅ %s → %s", done, total, fn, tag_path)
        if on_file:
            on_file(done, total, {"status": "ok", "filename": fn,
                    "match": None, "error": None,
                    "tags": tag_path, "hls_ok": hls_ok, "vid": vid})

    result = {"ok": ok, "dup": dup, "invalid": invalid, "error": error,
              "moved": moved, "total": total}
    _log.info("入库完成: 成功%d 重复%d 无效%d 错误%d 移动%d / 共%d",
              ok, dup, invalid, error, moved, total)

    # 导出备份
    try:
        from components.library import current_id
        dump_video(current_id())
    except Exception:
        pass

    return result


def _find_dup_info(md5_val: str) -> str:
    """查库中与该 md5 重复的文件名，用于报告。"""
    from sqlmodel import select

    from components.models import Video
    try:
        with get_session("video") as session:
            video = session.exec(
                select(Video).where(Video.md5 == md5_val)
            ).first()
            if video:
                return os.path.basename(video.path)
    except Exception:
        pass
    return "未知"


def tags_str(tags: list) -> str:
    return "/".join(tags) if tags else "未分类"
