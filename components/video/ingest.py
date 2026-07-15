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
  ⑨ 回调报告: ✅ 成功 / ⚠ 重复(与xxx) / ❌ 失败(原因)

用法:
    from components.video.ingest import ingest_files

    def on_file(done, total, info):
        # info = {"status":"ok"|"dup"|"invalid"|"error",
        #         "filename":"xxx.mp4", "match":"...", "error":"..."}
        print(f"[{done}/{total}] {info['filename']}: {info['status']}")

    result = ingest_files(files, dur_config, on_file=on_file)
    # result = {"ok":6, "dup":3, "invalid":1, "error":0, "moved":6, "total":10}
"""
import os, shutil, logging

from components.video.scanner import capture_thumb, thumb_path_for, get_video_duration, check_video_valid
from components.hashing import file_hash, quick_hash
from components.database.video import add_one, hashes_exist, _connect
from components.tagger import duration_tag as _dur_tag, load_duration
from components.library import next_shard

_log = logging.getLogger("ingest")


def ingest_files(
    files: list[dict],
    dur_config: dict = None,
    on_file=None,
) -> dict:
    """逐条入库文件。每条依次执行 hash→查重→截图→时长→移动→入库。

    Args:
        files: [{"path": "D:/v.mp4", "tags": ["喜欢","3D","AI制作"]}, ...]
        dur_config: {"AI制作": "3min", "default": "5min", ...}
        on_file: 逐条回调 (done, total, info)
                 info = {"status": "ok"|"dup"|"invalid"|"error",
                         "filename": str, "match": str|None, "error": str|None}

    Returns:
        {"ok": N, "dup": N, "invalid": N, "error": N, "moved": N, "total": N}
    """
    if not files:
        return {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "moved": 0, "total": 0}

    if dur_config is None:
        dur_config = load_duration()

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

        # ── ② 计算哈希 ──
        fh = file_hash(fp)
        if not fh:
            _log.error("[%d/%d] 哈希失败: %s", done, total, fn)
            error += 1
            if on_file:
                on_file(done, total, {"status": "error", "filename": fn,
                        "match": None, "error": "文件哈希计算失败"})
            continue
        qh = quick_hash(fp)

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

        # ── ⑤ 时长 + tag4（先算，截图需要完整的4级标签路径）──
        dur = get_video_duration(fp)
        if dur:
            prod = tags[2] if len(tags) > 2 else "default"
            dur_tag = _dur_tag(dur, prod)
            if len(tags) > 3: tags[3] = dur_tag
            else: tags.append(dur_tag)

        # ── ⑥ 截图（tag4 已就位，路径正确）──
        tp = thumb_path_for(fp, tags)
        if not os.path.exists(tp):
            capture_thumb(fp, tp)
        thumb_val = tp if os.path.exists(tp) else ""

        # ── ⑦ 迁移文件 ──
        new_path = fp
        if tags and library:
            base_dir = os.path.join(library, "视频", *tags)
            shard_dir = next_shard(base_dir)           # 自动分片 a/b/c/...
            fn_noext, ext = os.path.splitext(fn)
            dst = os.path.join(shard_dir, fn)
            try:
                os.makedirs(shard_dir, exist_ok=True)
                if os.path.exists(dst):
                    dst = os.path.join(shard_dir, f"{fn_noext}_副本{ext}")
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

        # ── ⑧ 写入数据库 ──
        try:
            sz = os.path.getsize(new_path)
        except OSError:
            sz = 0

        vid = add_one(
            path=new_path, hash_val=fh,
            quick_hash=qh, file_size=sz, duration_min=dur,
            tags=tags, thumb=thumb_val,
        )
        if vid is None:
            _log.warning("[%d/%d] 入库失败(重复): %s", done, total, fn)
            dup += 1
            if on_file:
                on_file(done, total, {"status": "dup", "filename": fn,
                        "match": "DB UNIQUE约束", "error": "写入时发现重复"})
            continue

        # ── ⑨ 成功 ──
        ok += 1
        # 从目标路径反推分片字母
        shard_letter = os.path.basename(os.path.dirname(new_path)) if new_path != fp else "?"
        tag_path = f"{tags_str(tags)}/{shard_letter}"
        _log.info("[%d/%d] ✅ %s → %s", done, total, fn, tag_path)
        if on_file:
            on_file(done, total, {"status": "ok", "filename": fn,
                    "match": None, "error": None,
                    "tags": tag_path})

    result = {"ok": ok, "dup": dup, "invalid": invalid, "error": error,
              "moved": moved, "total": total}
    _log.info("入库完成: 成功%d 重复%d 无效%d 错误%d 移动%d / 共%d",
              ok, dup, invalid, error, moved, total)
    return result


def _find_dup_info(hash_val: str) -> str:
    """查库中与该 hash 重复的文件名，用于报告。"""
    try:
        conn = _connect()
        row = conn.execute(
            "SELECT path FROM videos WHERE hash=?", (hash_val,)
        ).fetchone()
        conn.close()
        if row:
            return os.path.basename(row["path"])
    except Exception:
        pass
    return "未知"


def tags_str(tags: list) -> str:
    return "/".join(tags) if tags else "未分类"
