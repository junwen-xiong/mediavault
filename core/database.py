"""数据库 — SQLite 唯一入口"""
import os, json, sqlite3, hashlib, time
from datetime import datetime

_DB_PATH = None
_id_counter = 0


def set_library(path: str):
    global _DB_PATH
    _DB_PATH = os.path.join(path, "config", "video_library.db")
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)


def init():
    conn = _connect()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS media (
            id        TEXT PRIMARY KEY,
            path      TEXT NOT NULL,
            hash      TEXT NOT NULL UNIQUE,
            quick_hash TEXT DEFAULT '',
            file_size INTEGER,
            duration_min REAL,
            media_type TEXT DEFAULT 'video',
            tags      TEXT DEFAULT '[]',
            tag1      TEXT DEFAULT '', tag2 TEXT DEFAULT '', tag3 TEXT DEFAULT '', tag4 TEXT DEFAULT '',
            thumb     TEXT DEFAULT '',
            added_at  TEXT,
            notes     TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_hash ON media(hash);
        CREATE INDEX IF NOT EXISTS idx_qhash ON media(quick_hash);
        CREATE INDEX IF NOT EXISTS idx_path ON media(path);
        CREATE INDEX IF NOT EXISTS idx_tag1 ON media(tag1);
        CREATE INDEX IF NOT EXISTS idx_tag2 ON media(tag2);
        CREATE INDEX IF NOT EXISTS idx_tag3 ON media(tag3);
    """)
    conn.commit(); conn.close()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _gen_id() -> str:
    global _id_counter
    _id_counter += 1
    return f"mv{datetime.now().strftime('%Y%m%d%H%M%S')}{_id_counter:04d}"


# ── 查重 ──────────────────────────────────────────────────

def hashes_exist(hashes: list[str], column: str = "hash") -> set[str]:
    if not hashes: return set()
    conn = _connect()
    ph = ','.join('?' * len(hashes))
    rows = conn.execute(f"SELECT {column} FROM media WHERE {column} IN ({ph})", hashes).fetchall()
    conn.close()
    return {r[0] for r in rows}


# ── 写入 ──────────────────────────────────────────────────

def batch_add(items: list[dict]) -> int:
    """批量入库 [{path, hash, quick_hash, size, tags, thumb, duration_min, media_type}]"""
    if not items: return 0
    conn = _connect(); ok = 0
    for v in items:
        try:
            tags = v.get("tags", [])
            conn.execute(
                "INSERT INTO media(id,path,hash,quick_hash,file_size,duration_min,media_type,tags,tag1,tag2,tag3,tag4,thumb,added_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_gen_id(), v["path"], v["hash"], v.get("quick_hash",""), v.get("size",0),
                 v.get("duration_min",0), v.get("media_type","video"),
                 json.dumps(tags, ensure_ascii=False),
                 tags[0] if len(tags)>0 else "", tags[1] if len(tags)>1 else "",
                 tags[2] if len(tags)>2 else "", tags[3] if len(tags)>3 else "",
                 v.get("thumb",""), datetime.now().strftime("%Y-%m-%d %H:%M"))
            ); ok += 1
        except sqlite3.IntegrityError: pass
    conn.commit(); conn.close()
    return ok


# ── 查询 ──────────────────────────────────────────────────

def search(kw: str = "", tag1: str = "", tag2: str = "", tag3: str = "",
           limit: int = 100, offset: int = 0) -> tuple[list[dict], int]:
    conn = _connect()
    sql, params = "SELECT * FROM media WHERE 1=1", []
    for col, val in [("tag1",tag1), ("tag2",tag2), ("tag3",tag3)]:
        if val: sql += f" AND {col}=?"; params.append(val)
    if kw: sql += " AND path LIKE ?"; params.append(f"%{kw}%")
    cnt = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
    rows = conn.execute(sql + " ORDER BY id LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
    conn.close()
    return [dict(r) for r in rows], cnt


def all_media() -> list[dict]:
    conn = _connect()
    rows = conn.execute("SELECT * FROM media ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_media(vid: str, **kwargs):
    """更新字段。tags 传 list 自动转 JSON。"""
    if "tags" in kwargs:
        tags = kwargs.pop("tags")
        for i in range(4):
            kwargs[f"tag{i+1}"] = tags[i] if len(tags) > i else ""
        kwargs["tags"] = json.dumps(tags, ensure_ascii=False)
    conn = _connect()
    sets = ", ".join(f"{k}=?" for k in kwargs)
    conn.execute(f"UPDATE media SET {sets} WHERE id=?", list(kwargs.values()) + [vid])
    conn.commit(); conn.close()


def delete_media(vid: str):
    conn = _connect()
    conn.execute("DELETE FROM media WHERE id=?", (vid,))
    conn.commit(); conn.close()
