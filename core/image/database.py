"""图集数据库 CRUD — 基于 core.library 当前库操作 albums 表

与 database.py 平行的模块，专管 albums 表的增删查改。
复用 library.current_db() 获取当前数据库路径。

API:
    add_album(path, fingerprint, **kw) -> str|None
    get_album(aid) -> dict|None
    delete_album(aid)
    find_albums(page, limit, search, tag1~4, sort) -> (list, total)
    album_hashes_exist(fingerprints) -> set
    update_album_tags(aid, new_tags) -> bool
    album_stats() -> dict
"""

import os, json, sqlite3, shutil, logging
from datetime import datetime

_log = logging.getLogger("album_database")


def _connect() -> sqlite3.Connection:
    """始终连接当前库的 image.db。"""
    from core.library import _db_path
    conn = sqlite3.connect(_db_path("image"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _gen_id() -> str:
    import random
    return f"a{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(0, 9999):04d}"


def _norm_tags(tags: list) -> tuple:
    t = list(tags)
    return (json.dumps(t, ensure_ascii=False),
            t[0] if len(t) > 0 else "",
            t[1] if len(t) > 1 else "",
            t[2] if len(t) > 2 else "",
            t[3] if len(t) > 3 else "")


# ══════════════════════════════════════════════════════════════
# 增
# ══════════════════════════════════════════════════════════════

def add_album(name: str, path: str, fingerprint: str, **kw) -> str | None:
    """单条入库图集。fingerprint 重复返回 None。"""
    tags = kw.pop("tags", [])
    tj, t1, t2, t3, t4 = _norm_tags(tags)
    try:
        conn = _connect()
        conn.execute(
            "INSERT INTO albums(id, name, path, source_path, fingerprint, "
            "image_count, file_size, tags, tag1, tag2, tag3, tag4, cover, added_at, notes) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_gen_id(), name, path, kw.get("source_path", ""), fingerprint,
             kw.get("image_count", 0), kw.get("file_size", 0),
             tj, t1, t2, t3, t4, kw.get("cover", ""),
             datetime.now().strftime("%Y-%m-%d %H:%M"), kw.get("notes", "")))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return None


# ══════════════════════════════════════════════════════════════
# 删
# ══════════════════════════════════════════════════════════════

def delete_album(aid: str):
    """删除图集记录 + 封面。图集文件夹不删。"""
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
    if not aids:
        return 0
    conn = _connect()
    ph = ','.join('?' * len(aids))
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


# ══════════════════════════════════════════════════════════════
# 改
# ══════════════════════════════════════════════════════════════

def update_album_tags(aid: str, new_tags: list[str]) -> bool:
    """改标签：移图集文件夹 + 移封面 + 更新数据库。"""
    old = get_album(aid)
    if not old:
        return False

    old_path = old["path"]
    old_cover = old.get("cover", "")
    new_tags = list(new_tags)
    while len(new_tags) < 4:
        new_tags.append("未知")

    from core.library import current_path, next_shard
    from core.tagger import to_path, TAG_EN
    from core.library import current_id, DATA_DIR

    # 新路径
    base_dir = os.path.join(current_path(), "图集", *new_tags)
    shard = next_shard(base_dir)
    name = os.path.basename(old_path)
    new_path = os.path.join(shard, name)
    if os.path.exists(new_path):
        suffix = 1
        while os.path.exists(f"{new_path}_{suffix}"):
            suffix += 1
        new_path = f"{new_path}_{suffix}"

    # 移文件夹
    if os.path.normpath(old_path) != os.path.normpath(new_path):
        try:
            os.makedirs(shard, exist_ok=True)
            shutil.move(old_path, new_path)
        except OSError:
            pass

    # 移封面
    en_path = to_path(new_tags[:4])
    new_cover_dir = os.path.join(DATA_DIR, current_id(), "thumbs", "image", en_path,
                                  os.path.basename(shard))
    new_cover = os.path.join(new_cover_dir, f"{name}.jpg")
    if old_cover and os.path.isfile(old_cover):
        try:
            os.makedirs(os.path.dirname(new_cover), exist_ok=True)
            shutil.move(old_cover, new_cover)
        except OSError:
            new_cover = old_cover

    tj, t1, t2, t3, t4 = _norm_tags(new_tags)
    conn = _connect()
    conn.execute(
        "UPDATE albums SET path=?, tags=?, tag1=?, tag2=?, tag3=?, tag4=?, cover=? WHERE id=?",
        (new_path, tj, t1, t2, t3, t4, new_cover, aid))
    conn.commit()
    conn.close()
    return True


# ══════════════════════════════════════════════════════════════
# 查
# ══════════════════════════════════════════════════════════════

def get_album(aid: str) -> dict | None:
    conn = _connect()
    row = conn.execute("SELECT * FROM albums WHERE id=?", (aid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def find_albums(page=1, limit=100, search="", tag1="", tag2="", tag3="", tag4="",
                sort="newest") -> tuple[list[dict], int]:
    ORDER = {
        "newest": "id DESC",
        "name": "name ASC",
        "count": "image_count DESC",
        "size": "file_size DESC",
    }
    conn = _connect()
    sql, params = "SELECT * FROM albums WHERE 1=1", []
    for col, val in [("tag1", tag1), ("tag2", tag2), ("tag3", tag3), ("tag4", tag4)]:
        if val and val != "全部":
            sql += f" AND {col}=?"
            params.append(val)
    if search:
        sql += " AND name LIKE ?"
        params.append(f"%{search}%")
    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
    offset = (page - 1) * limit
    rows = conn.execute(
        f"{sql} ORDER BY {ORDER.get(sort, ORDER['newest'])} LIMIT ? OFFSET ?",
        params + [limit, offset]).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def album_fingerprints_exist(fingerprints: list[str]) -> set[str]:
    """批量查重，返回已存在的指纹集合。"""
    if not fingerprints:
        return set()
    conn = _connect()
    ph = ','.join('?' * len(fingerprints))
    rows = conn.execute(
        f"SELECT fingerprint FROM albums WHERE fingerprint IN ({ph})",
        fingerprints).fetchall()
    conn.close()
    return {r[0] for r in rows}


def album_stats() -> dict:
    conn = _connect()
    total = conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0]
    rows = conn.execute("SELECT path FROM albums").fetchall()
    broken = sum(1 for r in rows if not os.path.exists(r[0]))
    ts = {}
    for lv, col in [("tag1", "喜好"), ("tag2", "类型"), ("tag3", "制作"), ("tag4", "规模")]:
        r = conn.execute(
            f"SELECT {lv}, COUNT(*) c FROM albums WHERE {lv}!='' GROUP BY {lv} ORDER BY c DESC"
        ).fetchall()
        ts[col] = {x[0]: x[1] for x in r}
    # 汇总图片数
    total_images = conn.execute("SELECT SUM(image_count) FROM albums").fetchone()[0] or 0
    conn.close()
    return {"total": total, "broken": broken, "total_images": total_images, "tags": ts}
