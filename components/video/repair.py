"""
库修复 — 扫描媒体目录，反推标签，更新数据库

流程:
  1. 删除所有失效记录（文件已不在磁盘）
  2. 递归扫描 视频/ 目录
  3. 从路径反推标签: 视频/喜欢/3D/AI制作/短/a/v.mp4 → ["喜欢","3D","AI制作","短"]
  4. 计算 hash，查 DB：存在 → UPDATE，不存在 → INSERT
  5. 同步生成封面截图

用法:
    from components.video.repair import repair_library
    result = repair_library(on_progress=lambda msg: print(msg))
    # {"total": N, "updated": N, "inserted": N, "deleted": N}
"""
import os, json, logging

from components.hashing import file_hash
from components.video.scanner import capture_thumb, thumb_path_for
from components.database.video import _connect, add_one
from components.library import current_path, current_id

_log = logging.getLogger("repair")


def repair_library(on_progress=None) -> dict:
    """修复当前库。返回统计字典。"""
    lib_path = current_path()
    video_dir = os.path.join(lib_path, "视频")
    _log.info(f"repair: lib_path={lib_path}, video_dir={video_dir}, exists={os.path.isdir(video_dir)}")
    if not os.path.isdir(video_dir):
        _log.warning(f"repair: 视频目录不存在: {video_dir}")
        return {"total": 0, "updated": 0, "inserted": 0, "deleted": 0, "error": "视频目录不存在"}

    conn = _connect()
    deleted = updated = inserted = total = 0

    # ── 1. 删失效 ──
    if on_progress: on_progress("检查失效记录...")
    rows = conn.execute("SELECT id, path, thumb FROM videos").fetchall()
    for r in rows:
        if not os.path.exists(r["path"]):
            # 删封面
            if r["thumb"] and os.path.isfile(r["thumb"]):
                try: os.remove(r["thumb"])
                except OSError: pass
            conn.execute("DELETE FROM videos WHERE id=?", (r["id"],))
            deleted += 1
    conn.commit()

    # ── 2. 扫描 + 反推标签 ──
    if on_progress: on_progress(f"扫描 {video_dir}...")
    for dp, _, fns in os.walk(video_dir):
        for fn in fns:
            if not fn.lower().endswith(('.mp4','.mov','.mkv','.avi','.flv','.wmv','.ts','.rmvb','.webm')):
                continue
            fp = os.path.join(dp, fn)
            if any(c in fn for c in '#?&%'): continue
            total += 1

            # 路径反推标签：过滤掉分片字母和视频根目录
            rel = os.path.relpath(dp, video_dir)
            tags = [t for t in rel.split(os.sep) if t and len(t) > 1]  # 跳过单字母分片
            tags = tags[:4]  # 最多4级
            tags_json = json.dumps(tags, ensure_ascii=False)

            if on_progress and total % 20 == 0:
                on_progress(f"处理 {total}: {fn}")

            h = file_hash(fp)
            if not h: continue

            # 截图
            tp = thumb_path_for(fp, tags)
            if not os.path.exists(tp):
                capture_thumb(fp, tp)
            thumb_val = tp if os.path.exists(tp) else ""

            try: sz = os.path.getsize(fp)
            except OSError: sz = 0

            existing = conn.execute("SELECT id FROM videos WHERE hash=?", (h,)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE videos SET path=?,tags=?,tag1=?,tag2=?,tag3=?,tag4=?,thumb=?,file_size=? WHERE hash=?",
                    (fp, tags_json,
                     tags[0] if len(tags)>0 else "", tags[1] if len(tags)>1 else "",
                     tags[2] if len(tags)>2 else "", tags[3] if len(tags)>3 else "",
                     thumb_val, sz, h))
                updated += 1
            else:
                vid = f"v{__import__('time').strftime('%Y%m%d%H%M%S')}{total:04d}"
                try:
                    conn.execute(
                        "INSERT OR IGNORE INTO videos(id,path,hash,file_size,tags,tag1,tag2,tag3,tag4,thumb,added_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (vid, fp, h, sz, tags_json,
                         tags[0] if len(tags)>0 else "", tags[1] if len(tags)>1 else "",
                         tags[2] if len(tags)>2 else "", tags[3] if len(tags)>3 else "",
                         thumb_val, __import__('datetime').datetime.now().strftime("%Y-%m-%d %H:%M")))
                    inserted += 1
                except Exception: pass

        conn.commit()

    conn.close()
    result = {"total": total, "updated": updated, "inserted": inserted, "deleted": deleted}
    _log.info("修复完成: %s", result)
    return result
