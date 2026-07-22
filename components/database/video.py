"""
Video database module — CRUD for videos table with many-to-many tag support (v3).

Schema (from components/library.py _VIDEO_SCHEMA):
    videos(id TEXT PK, md5 TEXT UNIQUE, path TEXT, file_size INTEGER,
           duration_min REAL, thumb TEXT, added_at TEXT, notes TEXT, favorite INTEGER)
    video_tag(video_md5 TEXT FK->videos(md5), tag_id INTEGER FK->tag(id),
              PK(video_md5, tag_id))
    tag(id INTEGER PK, name TEXT UNIQUE, slug TEXT, color TEXT, icon TEXT, created_at TEXT)

Tags are managed via the tagger module (set_tags_for_video/get_tags_for_video).
This module handles basic video CRUD + join table updates.
No file-move logic — tags are metadata only in v3.
"""

import os, sqlite3, logging
from datetime import datetime

_log = logging.getLogger("video_db")


def _connect():
    """Get a connection to the current video.db (WAL + foreign_keys enabled).

    Returns a sqlite3.Connection with row_factory = sqlite3.Row.
    """
    from components.library import current_db
    conn = sqlite3.connect(current_db(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _gen_id() -> str:
    """Generate a unique video ID: v{YYYYMMDDHHMMSS}{0001-9999}"""
    import random
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    seq = random.randint(0, 9999)
    return f"v{ts}{seq:04d}"


# ══════════════════════════════════════════════════════════════════
# CREATE
# ══════════════════════════════════════════════════════════════════


def add_one(path: str, md5_val: str, **kw) -> str | None:
    """Insert one video record.

    Tags are set separately via tagger.set_tags_for_video() after insertion.

    Args:
        path: full path of the video file in the library.
        md5_val: MD5 hash of the file (used for dedup).
        **kw: optional fields --
            id, file_size, duration_min, thumb, added_at, notes, favorite.

    Returns:
        The generated vid (str) on success, or None on duplicate md5.
    """
    conn = _connect()
    try:
        vid = kw.pop("id", _gen_id())
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        conn.execute(
            "INSERT INTO videos(id, md5, quick_hash, path, file_size, duration_min, "
            "thumb, added_at, notes, favorite) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (vid, md5_val, kw.get("quick_hash", ""), path,
             kw.get("file_size", 0),
             kw.get("duration_min", 0.0),
             kw.get("thumb", ""),
             kw.get("added_at", now),
             kw.get("notes", ""),
             kw.get("favorite", 0)))
        conn.commit()
        return vid
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def add_batch(items: list[dict]) -> int:
    """Insert multiple videos in a single transaction.

    Each item dict must contain: path, md5.
    Optional keys: id, file_size, duration_min, thumb, added_at, notes, favorite.

    Returns: count of successfully inserted rows (duplicates skipped).
    """
    if not items:
        return 0
    conn = _connect()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    ok = 0
    for v in items:
        try:
            vid = v.get("id", _gen_id())
            conn.execute(
                "INSERT INTO videos(id, md5, path, file_size, duration_min, "
                "thumb, added_at, notes, favorite) VALUES(?,?,?,?,?,?,?,?,?)",
                (vid, v["md5"], v["path"],
                 v.get("file_size", 0),
                 v.get("duration_min", 0.0),
                 v.get("thumb", ""),
                 v.get("added_at", now),
                 v.get("notes", ""),
                 v.get("favorite", 0)))
            ok += 1
        except sqlite3.IntegrityError:
            pass
    conn.commit()
    conn.close()
    return ok


# ══════════════════════════════════════════════════════════════════
# READ
# ══════════════════════════════════════════════════════════════════


def get_one(vid: str) -> dict | None:
    """Get a single video by id, with tags list attached.

    Returns: dict with all videos columns + 'tags' (list of tag name strings),
             or None if not found.
    """
    conn = _connect()
    row = conn.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
    if not row:
        conn.close()
        return None
    result = dict(row)
    # Attach tag names from the join table
    tag_rows = conn.execute(
        "SELECT t.name FROM tag t "
        "JOIN video_tag vt ON t.id = vt.tag_id "
        "WHERE vt.video_md5 = ? ORDER BY t.name",
        (result["md5"],)).fetchall()
    result["tags"] = [r[0] for r in tag_rows]
    conn.close()
    return result


def get_by_md5(md5_val: str) -> dict | None:
    """Get a single video by md5 hash, with tags list attached."""
    conn = _connect()
    row = conn.execute("SELECT * FROM videos WHERE md5=?", (md5_val,)).fetchone()
    if not row:
        conn.close()
        return None
    result = dict(row)
    tag_rows = conn.execute(
        "SELECT t.name FROM tag t "
        "JOIN video_tag vt ON t.id = vt.tag_id "
        "WHERE vt.video_md5 = ? ORDER BY t.name",
        (result["md5"],)).fetchall()
    result["tags"] = [r[0] for r in tag_rows]
    conn.close()
    return result


def hashes_exist(md5_values: list[str]) -> set[str]:
    """Check which md5 values already exist in the database (dedup check).

    Args:
        md5_values: list of md5 hash strings to check.

    Returns:
        Set of md5 values that already exist in the videos table.
    """
    if not md5_values:
        return set()
    conn = _connect()
    ph = ",".join("?" * len(md5_values))
    rows = conn.execute(f"SELECT md5 FROM videos WHERE md5 IN ({ph})", md5_values).fetchall()
    conn.close()
    return {r[0] for r in rows}


def find(page: int = 1, limit: int = 100, search: str = "",
         tags: list[str] | None = None, sort: str = "newest") -> tuple[list[dict], int]:
    """Paginated video search with optional multi-tag filtering (AND semantics).

    When `tags` is provided, only videos tagged with ALL of the specified tag
    names are returned (via JOIN + GROUP BY + HAVING).

    Args:
        page: 1-based page number.
        limit: items per page.
        search: filter by path containing this substring.
        tags: list of tag name strings (AND filter). Pass None or empty for no tag filter.
        sort: sort order key — "newest", "oldest", "name", "duration", "size".

    Returns:
        (list of dict rows, total count).
    """
    ORDER = {
        "newest": "v.id DESC",
        "oldest": "v.id ASC",
        "name": "v.path ASC",
        "duration": "v.duration_min ASC",
        "size": "v.file_size DESC",
    }
    conn = _connect()

    base_from = "FROM videos v"
    base_where = "WHERE 1=1"
    params: list = []

    if search:
        base_where += " AND v.path LIKE ?"
        params.append(f"%{search}%")

    if tags:
        ph = ",".join("?" * len(tags))
        tag_join = (" JOIN video_tag vt ON v.md5 = vt.video_md5"
                    " JOIN tag t ON vt.tag_id = t.id")
        tag_where = f" AND t.name IN ({ph})"
        count_sql = ("SELECT COUNT(*) FROM ("
                     f" SELECT v.id {base_from}{tag_join}{base_where}{tag_where}"
                     f" GROUP BY v.md5 HAVING COUNT(DISTINCT t.name) = ?"
                     ")")
        data_sql = (f"SELECT v.* {base_from}{tag_join}{base_where}{tag_where}"
                    f" GROUP BY v.md5 HAVING COUNT(DISTINCT t.name) = ?")
        total_params = params + list(tags) + [len(tags)]
        data_params = params + list(tags) + [len(tags)]
    else:
        count_sql = f"SELECT COUNT(*) {base_from} {base_where}"
        data_sql = f"SELECT v.* {base_from} {base_where}"
        total_params = list(params)
        data_params = list(params)

    total = conn.execute(count_sql, total_params).fetchone()[0]
    offset = (page - 1) * limit
    order = ORDER.get(sort, ORDER["newest"])
    rows = conn.execute(
        f"{data_sql} ORDER BY {order} LIMIT ? OFFSET ?",
        data_params + [limit, offset]
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


# ══════════════════════════════════════════════════════════════════
# DELETE
# ══════════════════════════════════════════════════════════════════


def delete_one(vid: str):
    """Delete a video by id.

    CASCADE removes associated video_tag rows. The thumb file on disk is
    also removed if it exists.
    """
    conn = _connect()
    row = conn.execute("SELECT thumb FROM videos WHERE id=?", (vid,)).fetchone()
    if row and row["thumb"] and os.path.isfile(row["thumb"]):
        try:
            os.remove(row["thumb"])
        except OSError:
            pass
    conn.execute("DELETE FROM videos WHERE id=?", (vid,))
    conn.commit()
    conn.close()


def delete_batch(vids: list[str]) -> int:
    """Delete multiple videos by id.

    CASCADE handles video_tag cleanup. Thumb files are also removed.
    Returns: number of vids passed (regardless of whether they existed).
    """
    if not vids:
        return 0
    conn = _connect()
    ph = ",".join("?" * len(vids))
    rows = conn.execute(f"SELECT thumb FROM videos WHERE id IN ({ph})", vids).fetchall()
    for r in rows:
        if r["thumb"] and os.path.isfile(r["thumb"]):
            try:
                os.remove(r["thumb"])
            except OSError:
                pass
    conn.execute(f"DELETE FROM videos WHERE id IN ({ph})", vids)
    conn.commit()
    conn.close()
    return len(vids)


# ══════════════════════════════════════════════════════════════════
# UPDATE
# ══════════════════════════════════════════════════════════════════


def update_one(vid: str, **kw):
    """Update simple scalar fields of a video record.

    Allowed fields: path, file_size, duration_min, thumb, notes, favorite, added_at.
    Tags are managed via tagger.set_tags_for_video() — do NOT pass tags here.
    """
    allowed = {"path", "file_size", "duration_min", "thumb", "notes", "favorite", "added_at",
               "vcodec", "acodec"}
    updates = {k: v for k, v in kw.items() if k in allowed}
    if not updates:
        return
    conn = _connect()
    sets = ", ".join(f"{k}=?" for k in updates)
    conn.execute(f"UPDATE videos SET {sets} WHERE id=?", list(updates.values()) + [vid])
    conn.commit()
    conn.close()


def update_tags_batch(vids: list[str], tag_names: list[str]) -> int:
    """Set the same tags for multiple videos, replacing any existing tags.

    Operates directly on the video_tag join table in a single transaction.
    Tags that don't exist yet are auto-created via tagger.tag_find_or_create().

    Args:
        vids: list of video IDs.
        tag_names: list of tag name strings to assign to every video.

    Returns: count of videos actually processed.
    """
    if not vids or not tag_names:
        return 0

    from components.tagger import tag_find_or_create

    # Ensure all tags exist in the tag table (creates if missing)
    tag_ids = [tag_find_or_create(name)["id"] for name in tag_names]

    conn = _connect()
    ph = ",".join("?" * len(vids))
    rows = conn.execute(f"SELECT md5 FROM videos WHERE id IN ({ph})", vids).fetchall()
    md5s = [r[0] for r in rows]
    if not md5s:
        conn.close()
        return 0

    # Replace all tags for these videos in one transaction
    md5_ph = ",".join("?" * len(md5s))
    conn.execute(f"DELETE FROM video_tag WHERE video_md5 IN ({md5_ph})", md5s)

    for md5 in md5s:
        for tid in tag_ids:
            conn.execute(
                "INSERT OR IGNORE INTO video_tag(video_md5, tag_id) VALUES(?,?)",
                (md5, tid))

    conn.commit()
    conn.close()
    return len(md5s)


# ══════════════════════════════════════════════════════════════════
# TAG ASSOCIATION
# ══════════════════════════════════════════════════════════════════


def get_tags(md5_val: str) -> list[dict]:
    """获取视频的所有标签"""
    conn = _connect()
    rows = conn.execute("""
        SELECT t.id, t.name, t.slug, t.color, t.icon
        FROM tag t JOIN video_tag vt ON t.id = vt.tag_id
        WHERE vt.video_md5 = ? ORDER BY t.name
    """, (md5_val,)).fetchall()
    conn.close()
    return [{"id": r[0], "name": r[1], "slug": r[2], "color": r[3], "icon": r[4]}
            for r in rows]


def set_tags(md5_val: str, tag_names: list[str]):
    """设置视频的标签（替换全部）"""
    from components.tagger import tag_find_or_create
    conn = _connect()
    tag_ids = []
    for name in tag_names:
        t = tag_find_or_create(name)
        if t: tag_ids.append(t["id"])
    conn.execute("DELETE FROM video_tag WHERE video_md5=?", (md5_val,))
    conn.executemany("INSERT OR IGNORE INTO video_tag(video_md5, tag_id) VALUES(?,?)",
                     [(md5_val, tid) for tid in tag_ids])
    conn.commit()
    conn.close()


# ══════════════════════════════════════════════════════════════════
# REPAIR
# ══════════════════════════════════════════════════════════════════


def repair_record(vid: str, on_step=None) -> dict:
    """逐项检测并修复一条视频记录。

    流程: 文件存在 → 文件有效 → 补 md5/quick_hash/file_size/duration/thumb.

    Args:
        vid: 视频ID
        on_step: 可选回调 (step_name: str)，每步通知UI

    Returns:
        {"ok": True/False, "fixed": [...], "errors": [...]}
    """
    import os
    from components.hashing import file_hash, quick_hash
    from components.video.scanner import check_video_valid, get_video_duration, capture_thumb, thumb_path_for

    result = {"ok": False, "fixed": [], "errors": []}

    def _step(s): on_step(s) if on_step else None

    # ① 记录存在
    _step("① 查询记录")
    entry = get_one(vid)
    if not entry:
        result["errors"].append("记录不存在"); return result

    # ② 文件存在
    _step("② 检查文件")
    fp = entry["path"]
    if not os.path.exists(fp):
        result["errors"].append("文件缺失"); return result

    # ③ 文件有效
    _step("③ 检测有效性")
    ok, err = check_video_valid(fp)
    if not ok:
        result["errors"].append(f"文件损坏: {err}"); return result

    # ④ 逐项修复
    conn = _connect()
    try:
        # md5
        if not entry.get("md5"):
            _step("④ 计算 md5")
            fh = file_hash(fp)
            if fh:
                conn.execute("UPDATE videos SET md5=? WHERE id=?", (fh, vid))
                result["fixed"].append("md5")
                entry["md5"] = fh

        # quick_hash
        if not entry.get("quick_hash"):
            _step("④ 计算 quick_hash")
            qh = quick_hash(fp)
            if qh:
                conn.execute("UPDATE videos SET quick_hash=? WHERE id=?", (qh, vid))
                result["fixed"].append("quick_hash")

        # file_size
        if not entry.get("file_size"):
            _step("④ 获取文件大小")
            try:
                sz = os.path.getsize(fp)
                conn.execute("UPDATE videos SET file_size=? WHERE id=?", (sz, vid))
                result["fixed"].append("file_size")
            except Exception:
                pass

        # duration
        if not entry.get("duration_min"):
            _step("④ 检测时长")
            dur = get_video_duration(fp)
            if dur:
                conn.execute("UPDATE videos SET duration_min=? WHERE id=?", (dur, vid))
                result["fixed"].append("duration")

        # 截图
        thumb = entry.get("thumb", "")
        if not thumb or not os.path.exists(thumb):
            _step("④ 生成截图")
            md5_val = entry.get("md5", "")
            fn = os.path.basename(fp)
            tp = thumb_path_for(md5_val or vid, fn)
            os.makedirs(os.path.dirname(tp), exist_ok=True)
            if capture_thumb(fp, tp):
                conn.execute("UPDATE videos SET thumb=? WHERE id=?", (tp, vid))
                result["fixed"].append("截图")

        # 补编码信息
        if not entry.get("vcodec") or not entry.get("acodec"):
            _step("④ 探测编码")
            try:
                from components.transcode import probe
                info = probe(fp)
                if info:
                    up = {}
                    if info.get("vcodec"): up["vcodec"] = info["vcodec"]
                    if info.get("acodec"): up["acodec"] = info["acodec"]
                    if up:
                        conn.execute(
                            f"UPDATE videos SET {', '.join(f'{k}=?' for k in up)} WHERE id=?",
                            list(up.values()) + [vid])
                        result["fixed"].append("编码")
            except Exception:
                pass

        # 补横竖屏标签
        if entry.get("md5"):
            existing_tags = [t["name"] for t in get_tags(entry["md5"])]
            has_orientation = any(t in ("横屏", "竖屏") for t in existing_tags)
            if not has_orientation:
                from components.video.scanner import get_video_resolution
                w, h = get_video_resolution(fp)
                if w > 0 and h > 0:
                    orientation = "横屏" if w >= h else "竖屏"
                    existing_tags.append(orientation)
                    set_tags(entry["md5"], existing_tags)
                    result["fixed"].append(orientation)

        conn.commit()
        result["ok"] = True
    except Exception as e:
        result["errors"].append(str(e))
    finally:
        conn.close()

    return result


# ══════════════════════════════════════════════════════════════════
# STATS
# ══════════════════════════════════════════════════════════════════


def stats() -> dict:
    """Library statistics.

    Returns: {
        "total": int,               # total video count
        "broken": int,              # videos whose file path no longer exists
        "total_duration": float,    # sum of all durations in minutes
        "tags": {name: count, ...}  # flat tag distribution across all videos
    }
    """
    conn = _connect()
    total = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]

    rows = conn.execute("SELECT path FROM videos").fetchall()
    broken = sum(1 for r in rows if not os.path.exists(r[0]))

    total_dur = conn.execute(
        "SELECT COALESCE(SUM(duration_min), 0) FROM videos").fetchone()[0]

    # Flat tag distribution across all tags (no hierarchy)
    tag_rows = conn.execute("""
        SELECT t.name, COUNT(DISTINCT vt.video_md5) AS c
        FROM tag t
        JOIN video_tag vt ON t.id = vt.tag_id
        GROUP BY t.name
        ORDER BY c DESC
    """).fetchall()
    tag_stats = {r["name"]: r["c"] for r in tag_rows}

    conn.close()
    return {
        "total": total,
        "broken": broken,
        "total_duration": total_dur,
        "tags": tag_stats,
    }


# ══════════════════════════════════════════════════════════════════
# BATCH REPAIR / CHECK
# ══════════════════════════════════════════════════════════════════


def repair_all_records(on_progress=None) -> dict:
    """批量修复所有视频记录。

    Args:
        on_progress: 回调 (done, total, msg)

    Returns:
        {"total": int, "fixed": int, "skipped": int, "errors": int}
    """
    conn = _connect()
    rows = conn.execute("SELECT id FROM videos ORDER BY id").fetchall()
    conn.close()

    total = len(rows)
    fixed = skipped = errors = 0

    for i, r in enumerate(rows):
        vid = r[0]
        res = repair_record(vid)
        if res["ok"]:
            if res["fixed"]:
                fixed += 1
            else:
                skipped += 1
        else:
            errors += 1

        if on_progress:
            on_progress(i + 1, total,
                        f"[{i+1}/{total}] 修复{fixed} 跳过{skipped} 失败{errors}")

    return {"total": total, "fixed": fixed, "skipped": skipped, "errors": errors}


def check_all_records(on_progress=None) -> dict:
    """全量检查所有视频记录，分类问题。

    Args:
        on_progress: 回调 (done, total, msg)

    Returns:
        {"total": int, "ok": int,
         "missing_file": [{id, path}],
         "corrupted": [{id, path}],
         "try_find": [{id, path, md5}],
         "missing_hash": [{id, path}],
         "missing_duration": [{id, path}],
         "missing_thumb": [{id, path}],
         "missing_size": [{id, path}]}
    """
    from components.video.scanner import scan_videos, check_video_valid
    from components.library import current_path

    library_root = current_path()
    video_dir = os.path.join(library_root, "视频") if library_root else ""

    conn = _connect()
    rows = conn.execute(
        "SELECT id, md5, path, file_size, duration_min, thumb "
        "FROM videos ORDER BY id").fetchall()
    conn.close()

    total = len(rows)
    result = {
        "total": total, "ok": 0,
        "missing_file": [], "corrupted": [], "try_find": [],
        "missing_hash": [], "missing_duration": [], "missing_thumb": [],
        "missing_size": [],
    }

    # 扫描库中实际文件 → 用于 try_find
    lib_files = {}
    if os.path.isdir(video_dir):
        for fp in scan_videos(video_dir):
            lib_files[os.path.basename(fp)] = fp

    for i, r in enumerate(rows):
        vid = r["id"]; path = r["path"]; md5_val = r["md5"]
        info = {"id": vid, "path": path}

        if on_progress:
            on_progress(i + 1, total, f"[{i+1}/{total}] 检查: {os.path.basename(path)}")

        # 文件丢失
        if not os.path.isfile(path):
            result["missing_file"].append(info)
            # 尝试在库中找到
            fn = os.path.basename(path)
            if fn in lib_files:
                result["try_find"].append({**info, "md5": md5_val,
                                           "found_path": lib_files[fn]})
            continue

        # 文件损坏
        ok_valid, err = check_video_valid(path)
        if not ok_valid:
            result["corrupted"].append(info)
            continue

        # 缺字段
        if not md5_val:
            result["missing_hash"].append(info)
        if not r["duration_min"]:
            result["missing_duration"].append(info)
        if not r["thumb"] or not os.path.exists(r["thumb"]):
            result["missing_thumb"].append(info)
        if not r["file_size"]:
            result["missing_size"].append(info)

        result["ok"] += 1

    return result
