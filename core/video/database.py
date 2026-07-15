"""
数据库 CRUD — 基于 core.library 的当前库进行操作

本模块不管理库的创建/切换，只提供数据读写。库管理请用 core.library。
所有操作自动使用 library.current() 返回的数据库。
"""
import os, json, sqlite3, shutil, logging
from datetime import datetime

_log = logging.getLogger("database")


# ══════════════════════════════════════════════════════════════
# 内部连接
# ══════════════════════════════════════════════════════════════

def _connect() -> sqlite3.Connection:
    from core.library import current_db
    conn = sqlite3.connect(current_db())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _gen_id() -> str:
    import random
    return f"v{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(0,9999):04d}"


def _norm_tags(tags: list) -> tuple:
    t = list(tags)
    return (json.dumps(t, ensure_ascii=False),
            t[0] if len(t) > 0 else "", t[1] if len(t) > 1 else "",
            t[2] if len(t) > 2 else "", t[3] if len(t) > 3 else "")


# ══════════════════════════════════════════════════════════════
# 增
# ══════════════════════════════════════════════════════════════

def add_one(path: str, hash_val: str, **kw) -> str | None:
    tags = kw.pop("tags", [])
    tj, t1, t2, t3, t4 = _norm_tags(tags)
    try:
        conn = _connect()
        conn.execute(
            "INSERT INTO videos(id,path,hash,quick_hash,file_size,duration_min,"
            "tags,tag1,tag2,tag3,tag4,thumb,added_at,notes) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_gen_id(), path, hash_val, kw.get("quick_hash",""),
             kw.get("file_size",0), kw.get("duration_min",0),
             tj, t1, t2, t3, t4, kw.get("thumb",""),
             datetime.now().strftime("%Y-%m-%d %H:%M"), kw.get("notes","")))
        conn.commit(); conn.close()
        return True
    except sqlite3.IntegrityError:
        return None


def add_batch(items: list[dict]) -> int:
    if not items: return 0
    conn = _connect(); ok = 0
    for v in items:
        try:
            tags = v.get("tags", [])
            tj, t1, t2, t3, t4 = _norm_tags(tags)
            conn.execute(
                "INSERT INTO videos(id,path,hash,quick_hash,file_size,duration_min,"
                "tags,tag1,tag2,tag3,tag4,thumb,added_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_gen_id(), v["path"], v["hash"], v.get("quick_hash",""),
                 v.get("size",0), v.get("duration_min",0),
                 tj, t1, t2, t3, t4, v.get("thumb",""),
                 datetime.now().strftime("%Y-%m-%d %H:%M")))
            ok += 1
        except sqlite3.IntegrityError: pass
    conn.commit(); conn.close()
    return ok


# ══════════════════════════════════════════════════════════════
# 删
# ══════════════════════════════════════════════════════════════

def delete_one(vid: str):
    conn = _connect()
    row = conn.execute("SELECT thumb FROM videos WHERE id=?", (vid,)).fetchone()
    if row and row["thumb"] and os.path.isfile(row["thumb"]):
        try: os.remove(row["thumb"])
        except OSError: pass
    conn.execute("DELETE FROM videos WHERE id=?", (vid,))
    conn.commit(); conn.close()


def delete_batch(vids: list[str]) -> int:
    if not vids: return 0
    conn = _connect()
    ph = ','.join('?' * len(vids))
    rows = conn.execute(f"SELECT thumb FROM videos WHERE id IN ({ph})", vids).fetchall()
    for r in rows:
        if r["thumb"] and os.path.isfile(r["thumb"]):
            try: os.remove(r["thumb"])
            except OSError: pass
    conn.execute(f"DELETE FROM videos WHERE id IN ({ph})", vids)
    conn.commit(); conn.close()
    return len(vids)


# ══════════════════════════════════════════════════════════════
# 改
# ══════════════════════════════════════════════════════════════

def retag_one(vid: str, new_tags: list[str]) -> bool:
    """改标签：移文件 + 移封面 + 更新数据库。保持文件和封面路径一一对应。

    返回 True 表示成功。
    """
    old = get_one(vid)
    if not old: return False

    old_path = old["path"]
    old_thumb = old.get("thumb", "")
    new_tags = list(new_tags)
    while len(new_tags) < 4:
        new_tags.append("未知")

    # 新路径
    from core.library import current_path, next_shard
    from core.tagger import to_path
    from core.scanner import thumb_path_for

    base_dir = os.path.join(current_path(), "视频", *new_tags)
    shard = next_shard(base_dir)
    fn = os.path.basename(old_path)
    new_path = os.path.join(shard, fn)
    if os.path.exists(new_path):
        n, e = os.path.splitext(fn)
        new_path = os.path.join(shard, f"{n}_副本{e}")

    # 移文件
    if os.path.normpath(old_path) != os.path.normpath(new_path):
        try:
            os.makedirs(shard, exist_ok=True)
            shutil.move(old_path, new_path)
        except OSError:
            pass

    # 移封面（路径对应新的标签层级）
    new_thumb = thumb_path_for(new_path, new_tags)
    if old_thumb and os.path.isfile(old_thumb):
        try:
            os.makedirs(os.path.dirname(new_thumb), exist_ok=True)
            shutil.move(old_thumb, new_thumb)
        except OSError:
            new_thumb = old_thumb  # 移动失败保留旧路径

    # 更新数据库
    tj, t1, t2, t3, t4 = _norm_tags(new_tags)
    conn = _connect()
    conn.execute(
        "UPDATE videos SET path=?,tags=?,tag1=?,tag2=?,tag3=?,tag4=?,thumb=? WHERE id=?",
        (new_path, tj, t1, t2, t3, t4, new_thumb, vid))
    conn.commit(); conn.close()
    return True


def update_one(vid: str, **kw):
    if "tags" in kw:
        tags = kw.pop("tags")
        tj, t1, t2, t3, t4 = _norm_tags(tags)
        kw["tags"] = tj; kw["tag1"] = t1; kw["tag2"] = t2
        kw["tag3"] = t3; kw["tag4"] = t4
    conn = _connect()
    sets = ", ".join(f"{k}=?" for k in kw)
    conn.execute(f"UPDATE videos SET {sets} WHERE id=?", list(kw.values()) + [vid])
    conn.commit(); conn.close()


def update_tags_batch(vids: list[str], tags: list[str]) -> int:
    if not vids: return 0
    tj, t1, t2, t3, t4 = _norm_tags(tags)
    conn = _connect()
    ph = ','.join('?' * len(vids))
    conn.execute(f"UPDATE videos SET tags=?,tag1=?,tag2=?,tag3=?,tag4=? WHERE id IN ({ph})",
                 [tj, t1, t2, t3, t4] + vids)
    conn.commit(); conn.close()
    return len(vids)


# ══════════════════════════════════════════════════════════════
# 查
# ══════════════════════════════════════════════════════════════

def get_one(vid: str) -> dict | None:
    conn = _connect()
    row = conn.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_by_hash(h: str) -> dict | None:
    conn = _connect()
    row = conn.execute("SELECT * FROM videos WHERE hash=?", (h,)).fetchone()
    conn.close()
    return dict(row) if row else None


def find(page=1, limit=100, search="", tag1="", tag2="", tag3="", tag4="",
         media_type="", sort="newest") -> tuple[list[dict], int]:
    ORDER = {
        "tag": "CASE tag1 WHEN '喜欢' THEN 0 WHEN '无感' THEN 1 WHEN '不喜欢' THEN 2 ELSE 3 END, tag2, tag3, tag4, id DESC",
        "newest": "id DESC", "name": "path ASC",
        "duration": "duration_min ASC", "size": "file_size DESC",
    }
    conn = _connect()
    sql, params = "SELECT * FROM videos WHERE 1=1", []
    for col, val in [("tag1",tag1),("tag2",tag2),("tag3",tag3),("tag4",tag4)]:
        if val and val != "全部": sql += f" AND {col}=?"; params.append(val)
    if search: sql += " AND path LIKE ?"; params.append(f"%{search}%")
    if media_type == "video":
        V = (".mp4",".mov",".mkv",".avi",".flv",".wmv",".ts",".rmvb",".webm")
        sql += f" AND ({' OR '.join(['path LIKE ?']*len(V))})"
        params.extend(f"%{e}" for e in V)
    elif media_type == "image":
        I = (".jpg",".jpeg",".png",".webp",".bmp",".gif",".tiff",".ico")
        sql += f" AND ({' OR '.join(['path LIKE ?']*len(I))})"
        params.extend(f"%{e}" for e in I)
    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
    offset = (page-1)*limit
    rows = conn.execute(f"{sql} ORDER BY {ORDER.get(sort, ORDER['newest'])} LIMIT ? OFFSET ?",
                        params + [limit, offset]).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def hashes_exist(hashes: list[str], column: str = "hash") -> set[str]:
    if not hashes: return set()
    conn = _connect()
    ph = ','.join('?' * len(hashes))
    rows = conn.execute(f"SELECT {column} FROM videos WHERE {column} IN ({ph})", hashes).fetchall()
    conn.close()
    return {r[0] for r in rows}


def stats() -> dict:
    conn = _connect()
    total = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
    rows = conn.execute("SELECT path FROM videos").fetchall()
    broken = sum(1 for r in rows if not os.path.exists(r[0]))
    ts = {}
    for lv, col in [("tag1","喜好"),("tag2","类型"),("tag3","制作"),("tag4","时长")]:
        r = conn.execute(f"SELECT {lv}, COUNT(*) c FROM videos WHERE {lv}!='' GROUP BY {lv} ORDER BY c DESC").fetchall()
        ts[col] = {x[0]:x[1] for x in r}
    conn.close()
    return {"total": total, "broken": broken, "tags": ts}


# ══════════════════════════════════════════════════════════════
# 单条修复
# ══════════════════════════════════════════════════════════════

def repair_record(vid: str) -> dict:
    """检查并修复单条记录的所有可自动生成字段。

    返回: {"ok": bool, "file_exists": bool, "file_valid": bool,
           "fixed": [修复的字段列表], "errors": [错误列表]}
    """
    from core.scanner import (file_hash as _fh, quick_hash as _qh,
                               capture_thumb as _ct, thumb_path_for as _tpf,
                               get_video_duration as _gvd, check_video_valid as _cvv)
    import os as _os, json as _json

    rec = get_one(vid)
    if not rec:
        return {"ok": False, "file_exists": False, "file_valid": False,
                "fixed": [], "errors": ["记录不存在"]}

    fp = rec["path"]
    fixed = []
    errors = []

    # 1. 检查源文件
    if not _os.path.exists(fp):
        return {"ok": False, "file_exists": False, "file_valid": False,
                "fixed": [], "errors": [f"文件不存在: {fp}"]}

    valid, err = _cvv(fp)
    if not valid:
        return {"ok": False, "file_exists": True, "file_valid": False,
                "fixed": [], "errors": [f"文件损坏: {err}"]}

    # 2. 检查并修复各字段
    updates = {}

    # hash
    if not rec.get("hash"):
        h = _fh(fp)
        if h:
            updates["hash"] = h
            fixed.append("hash")

    # quick_hash
    if not rec.get("quick_hash"):
        qh = _qh(fp)
        if qh:
            updates["quick_hash"] = qh
            fixed.append("quick_hash")

    # file_size
    try:
        sz = _os.path.getsize(fp)
    except OSError:
        sz = 0
    if not rec.get("file_size") or rec["file_size"] != sz:
        updates["file_size"] = sz
        fixed.append("file_size")

    # duration_min
    if not rec.get("duration_min"):
        dur = _gvd(fp)
        if dur:
            updates["duration_min"] = dur
            fixed.append("duration_min")

    # thumb
    thumb = rec.get("thumb", "")
    if not thumb or not _os.path.exists(thumb):
        tags = _json.loads(rec.get("tags", "[]")) if rec.get("tags") else []
        tp = _tpf(fp, tags)
        _os.makedirs(_os.path.dirname(tp), exist_ok=True)
        if _ct(fp, tp):
            updates["thumb"] = tp
            fixed.append("thumb")
        else:
            errors.append("封面生成失败")

    # 3. 更新数据库
    if updates:
        conn = _connect()
        sets = ", ".join(f"{k}=?" for k in updates)
        conn.execute(f"UPDATE videos SET {sets} WHERE id=?",
                     list(updates.values()) + [vid])
        conn.commit()
        conn.close()

    return {"ok": True, "file_exists": True, "file_valid": True,
            "fixed": fixed, "errors": errors}


def repair_all_records(on_progress=None) -> dict:
    """批量修复所有记录的可自动生成字段（hash/时长/封面/大小）。
    返回: {"total": N, "fixed": N, "skipped": N, "errors": N}
    """
    conn = _connect()
    rows = conn.execute("SELECT id FROM videos ORDER BY id").fetchall()
    conn.close()

    total = len(rows)
    fixed = skipped = errors = 0

    for i, r in enumerate(rows):
        vid = r["id"]
        if on_progress:
            on_progress(i + 1, total, vid)
        result = repair_record(vid)
        if result["fixed"]:
            fixed += 1
        elif result["errors"]:
            errors += 1
        else:
            skipped += 1

    return {"total": total, "fixed": fixed, "skipped": skipped, "errors": errors}


def check_all_records(on_progress=None) -> dict:
    """全量检查所有记录，分类报告问题。

    返回: {
        "total": 总记录数,
        "missing_file": [{"id":, "path":, "filename":}],    # 文件不存在
        "try_find": [{"id":, "path":, "filename":, "found_at":}],  # 找不到但搜索到了
        "corrupted": [{"id":, "path":, "filename":, "error":}],    # 文件损坏
        "missing_hash": [{"id":, "filename":}],
        "missing_duration": [{"id":, "filename":}],
        "missing_thumb": [{"id":, "filename":}],
        "missing_size": [{"id":, "filename":}],
        "ok": 正常记录数,
    }
    """
    import os as _os, json as _json
    conn = _connect()
    rows = conn.execute("SELECT * FROM videos ORDER BY id").fetchall()
    conn.close()

    result = {"total": len(rows), "missing_file": [], "try_find": [],
              "corrupted": [], "missing_hash": [], "missing_duration": [],
              "missing_thumb": [], "missing_size": [], "ok": 0}

    from core.library import current_path
    lib_root = current_path()
    video_root = _os.path.join(lib_root, "视频") if lib_root else ""

    for i, r in enumerate(rows):
        rec = dict(r)
        vid = rec["id"]
        fp = rec["path"]
        fn = _os.path.basename(fp)

        if on_progress:
            on_progress(i + 1, len(rows), fn)

        # 1. 文件是否存在
        if not _os.path.exists(fp):
            # 尝试根据文件名+标签在视频目录下搜索
            found = None
            if video_root and _os.path.isdir(video_root):
                for dp, _, fns in _os.walk(video_root):
                    if fn in fns:
                        found = _os.path.join(dp, fn)
                        break
            if found:
                result["try_find"].append({"id": vid, "path": fp, "filename": fn, "found_at": found})
            else:
                result["missing_file"].append({"id": vid, "path": fp, "filename": fn})
            continue

        # 2. 文件是否有效
        from core.scanner import check_video_valid as _cvv
        valid, err = _cvv(fp)
        if not valid:
            result["corrupted"].append({"id": vid, "path": fp, "filename": fn, "error": err})
            continue

        # 3. 检查各字段
        issues = []
        if not rec.get("hash"): result["missing_hash"].append({"id": vid, "filename": fn}); issues.append(1)
        if not rec.get("duration_min"): result["missing_duration"].append({"id": vid, "filename": fn}); issues.append(1)
        thumb = rec.get("thumb", "")
        if not thumb or not _os.path.exists(thumb): result["missing_thumb"].append({"id": vid, "filename": fn}); issues.append(1)
        if not rec.get("file_size"): result["missing_size"].append({"id": vid, "filename": fn}); issues.append(1)

        if not issues:
            result["ok"] += 1

    return result


# ══════════════════════════════════════════════════════════════
# 兼容别名
# ══════════════════════════════════════════════════════════════

_connect_direct = _connect  # 给需要直接连接的页面用
