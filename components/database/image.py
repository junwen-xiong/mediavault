"""
Image/Album database module — CRUD for albums table with many-to-many tag support (v3).

Schema (from components/library.py _IMAGE_SCHEMA):
    albums(id TEXT PK, name TEXT, path TEXT, fingerprint TEXT UNIQUE,
           image_count INTEGER, file_size INTEGER, cover TEXT,
           added_at TEXT, notes TEXT, favorite INTEGER)
    album_tag(album_fingerprint TEXT FK->albums(fingerprint), tag_id INTEGER FK->tag(id),
              PK(album_fingerprint, tag_id))
    tag(id INTEGER PK, name TEXT UNIQUE, slug TEXT, color TEXT, icon TEXT, created_at TEXT)

Tags are managed via the tagger module (set_tags_for_album/get_tags_for_album).
This module handles basic album CRUD + join table updates.
No file-move logic — tags are metadata only in v3.
"""

import os, sqlite3, logging
from datetime import datetime

_log = logging.getLogger("image_db")


def _connect():
    """Get a connection to the current image.db (WAL + foreign_keys enabled).

    Returns a sqlite3.Connection with row_factory = sqlite3.Row.
    """
    from components.library import _db_path
    conn = sqlite3.connect(_db_path("image"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _gen_id() -> str:
    """Generate a unique album ID: a{YYYYMMDDHHMMSS}{0001-9999}"""
    import random
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    seq = random.randint(0, 9999)
    return f"a{ts}{seq:04d}"


# ══════════════════════════════════════════════════════════════════
# CREATE
# ══════════════════════════════════════════════════════════════════


def add_one(path: str, name: str, fingerprint: str, **kw) -> str | None:
    """Insert one album record.

    Tags are set separately via tagger.set_tags_for_album() after insertion.

    Args:
        path: full path of the album folder in the library.
        name: folder name / display name.
        fingerprint: content fingerprint (used for dedup and FK in album_tag).
        **kw: optional fields --
            id, image_count, file_size, cover, added_at, notes, favorite.

    Returns:
        The generated aid (str) on success, or None on duplicate fingerprint.
    """
    conn = _connect()
    try:
        aid = kw.pop("id", _gen_id())
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        conn.execute(
            "INSERT INTO albums(id, name, path, fingerprint, image_count, "
            "file_size, cover, added_at, notes, favorite) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (aid, name, path, fingerprint,
             kw.get("image_count", 0),
             kw.get("file_size", 0),
             kw.get("cover", ""),
             kw.get("added_at", now),
             kw.get("notes", ""),
             kw.get("favorite", 0)))
        conn.commit()
        return aid
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def add_batch(items: list[dict]) -> int:
    """Insert multiple albums in a single transaction.

    Each item dict must contain: path, name, fingerprint.
    Optional keys: id, image_count, file_size, cover, added_at, notes, favorite.

    Returns: count of successfully inserted rows (duplicates skipped).
    """
    if not items:
        return 0
    conn = _connect()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    ok = 0
    for a in items:
        try:
            aid = a.get("id", _gen_id())
            conn.execute(
                "INSERT INTO albums(id, name, path, fingerprint, image_count, "
                "file_size, cover, added_at, notes, favorite) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (aid, a["name"], a["path"], a["fingerprint"],
                 a.get("image_count", 0),
                 a.get("file_size", 0),
                 a.get("cover", ""),
                 a.get("added_at", now),
                 a.get("notes", ""),
                 a.get("favorite", 0)))
            ok += 1
        except sqlite3.IntegrityError:
            pass
    conn.commit()
    conn.close()
    return ok


# ══════════════════════════════════════════════════════════════════
# READ
# ══════════════════════════════════════════════════════════════════


def get_album(aid: str) -> dict | None:
    """Get a single album by id, with tags list attached.

    Returns: dict with all albums columns + 'tags' (list of tag name strings),
             or None if not found.
    """
    conn = _connect()
    row = conn.execute("SELECT * FROM albums WHERE id=?", (aid,)).fetchone()
    if not row:
        conn.close()
        return None
    result = dict(row)
    # Attach tag names from the join table
    tag_rows = conn.execute(
        "SELECT t.name FROM tag t "
        "JOIN album_tag a ON t.id = a.tag_id "
        "WHERE a.album_fingerprint = ? ORDER BY t.name",
        (result["fingerprint"],)).fetchall()
    result["tags"] = [r[0] for r in tag_rows]
    conn.close()
    return result


def get_by_fingerprint(fp: str) -> dict | None:
    """Get an album by fingerprint, with tags list attached."""
    conn = _connect()
    row = conn.execute("SELECT * FROM albums WHERE fingerprint=?", (fp,)).fetchone()
    if not row:
        conn.close()
        return None
    result = dict(row)
    tag_rows = conn.execute(
        "SELECT t.name FROM tag t "
        "JOIN album_tag a ON t.id = a.tag_id "
        "WHERE a.album_fingerprint = ? ORDER BY t.name",
        (result["fingerprint"],)).fetchall()
    result["tags"] = [r[0] for r in tag_rows]
    conn.close()
    return result


def find_albums(page: int = 1, limit: int = 100, search: str = "",
                tags: list[str] | None = None,
                sort: str = "newest") -> tuple[list[dict], int]:
    """Paginated album search with optional multi-tag filtering (AND semantics).

    When `tags` is provided, only albums tagged with ALL of the specified tag
    names are returned (via JOIN + GROUP BY + HAVING).

    Args:
        page: 1-based page number.
        limit: items per page.
        search: filter by album name containing this substring.
        tags: list of tag name strings (AND filter). Pass None or [] for no tag filter.
        sort: sort order key — "newest", "name", "count", "size".

    Returns:
        (list of dict rows, total count).
    """
    ORDER = {
        "newest": "a.id DESC",
        "name": "a.name ASC",
        "count": "a.image_count DESC",
        "size": "a.file_size DESC",
    }
    conn = _connect()

    base_from = "FROM albums a"
    base_where = "WHERE 1=1"
    params: list = []

    if search:
        base_where += " AND a.name LIKE ?"
        params.append(f"%{search}%")

    if tags:
        ph = ",".join("?" * len(tags))
        tag_join = (" JOIN album_tag at2 ON a.fingerprint = at2.album_fingerprint"
                    " JOIN tag t ON at2.tag_id = t.id")
        tag_where = f" AND t.name IN ({ph})"
        count_sql = ("SELECT COUNT(*) FROM ("
                     f" SELECT a.id {base_from}{tag_join}{base_where}{tag_where}"
                     f" GROUP BY a.fingerprint HAVING COUNT(DISTINCT t.name) = ?"
                     ")")
        data_sql = (f"SELECT a.* {base_from}{tag_join}{base_where}{tag_where}"
                    f" GROUP BY a.fingerprint HAVING COUNT(DISTINCT t.name) = ?")
        total_params = params + list(tags) + [len(tags)]
        data_params = params + list(tags) + [len(tags)]
    else:
        count_sql = f"SELECT COUNT(*) {base_from} {base_where}"
        data_sql = f"SELECT a.* {base_from} {base_where}"
        total_params = list(params)
        data_params = list(params)

    try:
        total = conn.execute(count_sql, total_params).fetchone()[0]
    except Exception:
        import traceback, logging
        logging.getLogger("image").error(
            "find_albums SQL error\nSQL: %s\nParams: %s\n%s",
            count_sql, total_params, traceback.format_exc())
        raise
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


def delete_one(aid: str):
    """Delete an album by id.

    CASCADE removes associated album_tag rows. The cover file on disk is
    also removed if it exists.
    """
    conn = _connect()
    row = conn.execute("SELECT cover FROM albums WHERE id=?", (aid,)).fetchone()
    if row and row["cover"] and os.path.isfile(row["cover"]):
        try:
            os.remove(row["cover"])
        except OSError:
            pass
    conn.execute("DELETE FROM albums WHERE id=?", (aid,))
    conn.commit()
    conn.close()


def delete_albums_batch(aids: list[str]) -> int:
    """Delete multiple albums by id.

    CASCADE handles album_tag cleanup. Cover files are also removed.
    Returns: number of aids passed (regardless of whether they existed).
    """
    if not aids:
        return 0
    conn = _connect()
    ph = ",".join("?" * len(aids))
    rows = conn.execute(f"SELECT cover FROM albums WHERE id IN ({ph})", aids).fetchall()
    for r in rows:
        if r["cover"] and os.path.isfile(r["cover"]):
            try:
                os.remove(r["cover"])
            except OSError:
                pass
    conn.execute(f"DELETE FROM albums WHERE id IN ({ph})", aids)
    conn.commit()
    conn.close()
    return len(aids)


# ══════════════════════════════════════════════════════════════════
# UPDATE
# ══════════════════════════════════════════════════════════════════


def update_one(aid: str, **kw):
    """Update simple scalar fields of an album record.

    Allowed fields: name, path, image_count, file_size, cover, notes, favorite, added_at.
    Tags are managed via tagger.set_tags_for_album() — do NOT pass tags here.
    """
    allowed = {"name", "path", "image_count", "file_size", "cover",
               "notes", "favorite", "added_at"}
    updates = {k: v for k, v in kw.items() if k in allowed}
    if not updates:
        return
    conn = _connect()
    sets = ", ".join(f"{k}=?" for k in updates)
    conn.execute(f"UPDATE albums SET {sets} WHERE id=?", list(updates.values()) + [aid])
    conn.commit()
    conn.close()


def update_album_tags(aid: str, new_tags: list[str]) -> bool:
    """Update album tags — replaces all existing tags with new_tags.

    NOTE: This function ONLY updates the album_tag join table. No files are moved.
    Tags are pure metadata in the v3 architecture.

    Args:
        aid: album ID.
        new_tags: list of tag name strings to assign (replaces all existing).

    Returns: True on success, False if album not found.
    """
    conn = _connect()
    row = conn.execute("SELECT fingerprint FROM albums WHERE id=?", (aid,)).fetchone()
    if not row:
        conn.close()
        return False
    fp = row["fingerprint"]

    if new_tags:
        from components.tagger import tag_find_or_create
        tag_ids = [tag_find_or_create(name)["id"] for name in new_tags]

        conn.execute("DELETE FROM album_tag WHERE album_fingerprint=?", (fp,))
        for tid in tag_ids:
            conn.execute(
                "INSERT OR IGNORE INTO album_tag(album_fingerprint, tag_id) VALUES(?,?)",
                (fp, tid))
    else:
        conn.execute("DELETE FROM album_tag WHERE album_fingerprint=?", (fp,))

    conn.commit()
    conn.close()
    _log.info("图集标签已更新: %s → %s", aid, "/".join(new_tags) if new_tags else "(清空)")
    return True


# ══════════════════════════════════════════════════════════════════
# STATS
# ══════════════════════════════════════════════════════════════════


def album_stats() -> dict:
    """Album library statistics.

    Returns: {
        "total": int,               # total album count
        "broken": int,              # albums whose folder path no longer exists
        "total_images": int,        # sum of image_count across all albums
        "tags": {name: count, ...}  # flat tag distribution across all albums
    }
    """
    conn = _connect()
    total = conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0]

    rows = conn.execute("SELECT path FROM albums").fetchall()
    broken = sum(1 for r in rows if not os.path.exists(r[0]))

    total_images = conn.execute(
        "SELECT COALESCE(SUM(image_count), 0) FROM albums").fetchone()[0]

    # Flat tag distribution across all tags (no hierarchy)
    tag_rows = conn.execute("""
        SELECT t.name, COUNT(DISTINCT at2.album_fingerprint) AS c
        FROM tag t
        JOIN album_tag at2 ON t.id = at2.tag_id
        GROUP BY t.name
        ORDER BY c DESC
    """).fetchall()
    tag_stats = {r["name"]: r["c"] for r in tag_rows}

    conn.close()
    return {
        "total": total,
        "broken": broken,
        "total_images": total_images,
        "tags": tag_stats,
    }


# ══════════════════════════════════════════════════════════════════
# TAG ASSOCIATION
# ══════════════════════════════════════════════════════════════════


def get_tags(fp_val: str) -> list[dict]:
    """获取图集的所有标签"""
    conn = _connect()
    rows = conn.execute("""
        SELECT t.id, t.name, t.slug, t.color, t.icon
        FROM tag t JOIN album_tag at2 ON t.id = at2.tag_id
        WHERE at2.album_fingerprint = ? ORDER BY t.name
    """, (fp_val,)).fetchall()
    conn.close()
    return [{"id": r[0], "name": r[1], "slug": r[2], "color": r[3], "icon": r[4]}
            for r in rows]


def set_tags(fp_val: str, tag_names: list[str]):
    """设置图集的标签（替换全部）"""
    from components.tagger import tag_find_or_create
    conn = _connect()
    tag_ids = []
    for name in tag_names:
        t = tag_find_or_create(name)
        if t: tag_ids.append(t["id"])
    conn.execute("DELETE FROM album_tag WHERE album_fingerprint=?", (fp_val,))
    conn.executemany("INSERT OR IGNORE INTO album_tag(album_fingerprint, tag_id) VALUES(?,?)",
                     [(fp_val, tid) for tid in tag_ids])
    conn.commit()
    conn.close()


# ══════════════════════════════════════════════════════════════════
# REPAIR
# ══════════════════════════════════════════════════════════════════


def repair_record(aid: str, on_step=None) -> dict:
    """逐项检测并修复一条图集记录。

    流程: 记录存在 → 文件夹存在 → 文件夹有效 → 补 fingerprint/image_count/file_size/cover.

    Args:
        aid: 图集ID
        on_step: 可选回调 (step_name: str)，每步通知UI

    Returns:
        {"ok": True/False, "fixed": [...], "errors": [...]}
    """
    from components.image.scanner import _scan_single_album, generate_album_thumb, album_thumb_path

    result = {"ok": False, "fixed": [], "errors": []}

    def _step(s):
        if on_step: on_step(s)

    # ① 记录存在
    _step("① 查询记录")
    entry = get_album(aid)
    if not entry:
        result["errors"].append("记录不存在"); return result

    # ② 文件夹存在
    _step("② 检查文件夹")
    fp_path = entry["path"]
    if not os.path.isdir(fp_path):
        result["errors"].append("文件夹缺失"); return result

    # ③ 文件夹有效（有图片）
    _step("③ 检测有效性")
    info = _scan_single_album(fp_path, entry.get("name", os.path.basename(fp_path)))
    if not info or info["image_count"] == 0:
        result["errors"].append("文件夹无图片"); return result

    # ④ 逐项修复
    conn = _connect()
    try:
        # fingerprint
        if not entry.get("fingerprint"):
            _step("④ 计算指纹")
            conn.execute("UPDATE albums SET fingerprint=? WHERE id=?",
                         (info["fingerprint"], aid))
            result["fixed"].append("fingerprint")
            entry["fingerprint"] = info["fingerprint"]

        # image_count
        if not entry.get("image_count"):
            _step("④ 更新张数")
            conn.execute("UPDATE albums SET image_count=? WHERE id=?",
                         (info["image_count"], aid))
            result["fixed"].append("image_count")

        # file_size
        if not entry.get("file_size"):
            _step("④ 更新大小")
            conn.execute("UPDATE albums SET file_size=? WHERE id=?",
                         (info["total_size"], aid))
            result["fixed"].append("file_size")

        # cover 缩略图
        cover = entry.get("cover", "")
        fp = entry.get("fingerprint", info["fingerprint"])
        if not cover or not os.path.exists(cover):
            _step("④ 生成封面")
            first = _find_first_image_local(fp_path)
            if first:
                thumb_dst = album_thumb_path(fp_path, fp)
                if generate_album_thumb(first, thumb_dst):
                    conn.execute("UPDATE albums SET cover=? WHERE id=?",
                                 (thumb_dst, aid))
                    result["fixed"].append("封面")

        conn.commit()
        result["ok"] = True
    except Exception as e:
        result["errors"].append(str(e))
    finally:
        conn.close()

    return result


def _find_first_image_local(folder: str) -> str:
    """在文件夹中找第一张图片"""
    from components.config import IMAGE_EXT
    try:
        for fn in sorted(os.listdir(folder)):
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                return os.path.join(folder, fn)
    except OSError:
        pass
    return ""


def repair_all_records(on_progress=None) -> dict:
    """批量修复所有图集记录。

    Args:
        on_progress: 回调 (done, total, msg)

    Returns:
        {"total": int, "fixed": int, "skipped": int, "errors": int}
    """
    conn = _connect()
    rows = conn.execute("SELECT id FROM albums ORDER BY id").fetchall()
    conn.close()

    total = len(rows)
    fixed = skipped = errors = 0

    for i, r in enumerate(rows):
        aid = r[0]
        res = repair_record(aid)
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
    """全量检查所有图集记录，分类问题。

    Args:
        on_progress: 回调 (done, total, msg)

    Returns:
        {"total": int, "ok": int,
         "missing_file": [{id, name, path}],
         "corrupted": [{id, name, path}],
         "try_find": [{id, name, path, fingerprint}],
         "missing_cover": [{id, name}],
         "missing_size": [{id, name}],
         "missing_count": [{id, name}]}
    """
    from components.image.scanner import _scan_single_album
    from components.library import current_path

    library_root = current_path()
    image_dir = os.path.join(library_root, "image") if library_root else ""

    conn = _connect()
    rows = conn.execute(
        "SELECT id, name, path, fingerprint, image_count, file_size, cover "
        "FROM albums ORDER BY id").fetchall()
    conn.close()

    total = len(rows)
    result = {
        "total": total, "ok": 0,
        "missing_file": [], "corrupted": [], "try_find": [],
        "missing_cover": [], "missing_size": [], "missing_count": [],
    }

    # 扫描库中实际存在的图集指纹 -> 路径映射（用于 try_find）
    fp_to_path = {}
    if os.path.isdir(image_dir):
        for bucket_name in os.listdir(image_dir):
            bucket = os.path.join(image_dir, bucket_name)
            if not os.path.isdir(bucket):
                continue
            try:
                for fn in os.listdir(bucket):
                    folder = os.path.join(bucket, fn)
                    if os.path.isdir(folder):
                        info = _scan_single_album(folder)
                        if info:
                            fp_to_path[info["fingerprint"]] = folder
            except OSError:
                pass

    for i, r in enumerate(rows):
        rid = r["id"]; name = r["name"]; path = r["path"]
        fp_val = r["fingerprint"]; cover = r["cover"]
        info = {"id": rid, "name": name, "path": path}

        if on_progress:
            on_progress(i + 1, total, f"[{i+1}/{total}] 检查: {name}")

        # 文件丢失
        if not os.path.isdir(path):
            result["missing_file"].append(info)
            # 尝试在库中找到
            if fp_val and fp_val in fp_to_path:
                result["try_find"].append({**info, "fingerprint": fp_val,
                                           "found_path": fp_to_path[fp_val]})
            continue

        # 文件夹损坏（无图片）
        album_info = _scan_single_album(path, name)
        if not album_info or album_info["image_count"] == 0:
            result["corrupted"].append(info)
            continue

        # 缺封面
        if not cover or not os.path.exists(cover):
            result["missing_cover"].append(info)

        # 缺字段
        if not r["file_size"]:
            result["missing_size"].append(info)
        if not r["image_count"]:
            result["missing_count"].append(info)

        result["ok"] += 1

    return result
