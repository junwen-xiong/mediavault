import os, json, sqlite3, shutil, logging
from datetime import datetime
_log = logging.getLogger("video_db")

def _connect():
    from components.library import current_db
    conn = sqlite3.connect(current_db())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def _gen_id():
    import random
    return f"v{datetime.now().strftime("%Y%m%d%H%M%S")}{random.randint(0,9999):04d}"

def _norm_tags(tags):
    t = list(tags)
    return (json.dumps(t, ensure_ascii=False),
            t[0] if len(t)>0 else "", t[1] if len(t)>1 else "",
            t[2] if len(t)>2 else "", t[3] if len(t)>3 else "")

def add_one(path, hash_val, **kw):
    tags = kw.pop("tags", [])
    tj, t1, t2, t3, t4 = _norm_tags(tags)
    try:
        conn = _connect()
        conn.execute(
            "INSERT INTO videos(id,path,hash,quick_hash,file_size,duration_min,tags,tag1,tag2,tag3,tag4,thumb,added_at,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_gen_id(), path, hash_val, kw.get("quick_hash",""), kw.get("file_size",0), kw.get("duration_min",0),
             tj, t1, t2, t3, t4, kw.get("thumb",""), datetime.now().strftime("%Y-%m-%d %H:%M"), kw.get("notes","")))
        conn.commit(); conn.close()
        return True
    except sqlite3.IntegrityError: return None

def add_batch(items):
    if not items: return 0
    conn = _connect(); ok = 0
    for v in items:
        try:
            tags = v.get("tags", [])
            tj, t1, t2, t3, t4 = _norm_tags(tags)
            conn.execute(
                "INSERT INTO videos(id,path,hash,quick_hash,file_size,duration_min,tags,tag1,tag2,tag3,tag4,thumb,added_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_gen_id(), v["path"], v["hash"], v.get("quick_hash",""), v.get("size",0), v.get("duration_min",0),
                 tj, t1, t2, t3, t4, v.get("thumb",""), datetime.now().strftime("%Y-%m-%d %H:%M")))
            ok += 1
        except sqlite3.IntegrityError: pass
    conn.commit(); conn.close()
    return ok

def delete_one(vid):
    conn = _connect()
    row = conn.execute("SELECT thumb FROM videos WHERE id=?", (vid,)).fetchone()
    if row and row["thumb"] and os.path.isfile(row["thumb"]):
        try: os.remove(row["thumb"])
        except OSError: pass
    conn.execute("DELETE FROM videos WHERE id=?", (vid,))
    conn.commit(); conn.close()

def delete_batch(vids):
    if not vids: return 0
    conn = _connect()
    ph = ",".join("?" * len(vids))
    rows = conn.execute(f"SELECT thumb FROM videos WHERE id IN ({ph})", vids).fetchall()
    for r in rows:
        if r["thumb"] and os.path.isfile(r["thumb"]):
            try: os.remove(r["thumb"])
            except OSError: pass
    conn.execute(f"DELETE FROM videos WHERE id IN ({ph})", vids)
    conn.commit(); conn.close()
    return len(vids)

def update_one(vid, **kw):
    if "tags" in kw:
        tags = kw.pop("tags")
        tj, t1, t2, t3, t4 = _norm_tags(tags)
        kw["tags"] = tj; kw["tag1"]=t1; kw["tag2"]=t2; kw["tag3"]=t3; kw["tag4"]=t4
    conn = _connect()
    sets = ", ".join(f"{k}=?" for k in kw)
    conn.execute(f"UPDATE videos SET {sets} WHERE id=?", list(kw.values()) + [vid])
    conn.commit(); conn.close()

def update_tags_batch(vids, tags):
    if not vids: return 0
    tj, t1, t2, t3, t4 = _norm_tags(tags)
    conn = _connect()
    ph = ",".join("?" * len(vids))
    conn.execute(f"UPDATE videos SET tags=?,tag1=?,tag2=?,tag3=?,tag4=? WHERE id IN ({ph})",
                 [tj,t1,t2,t3,t4] + vids)
    conn.commit(); conn.close()
    return len(vids)

def retag_one(vid, new_tags):
    old = get_one(vid)
    if not old: return False
    old_path = old["path"]; old_thumb = old.get("thumb","")
    new_tags = list(new_tags)
    while len(new_tags) < 4: new_tags.append("未知")
    from components.library import current_path, next_shard
    from components.tagger import to_path
    from components.video.scanner import thumb_path_for
    base_dir = os.path.join(current_path(), "视频", *new_tags)
    shard = next_shard(base_dir)
    fn = os.path.basename(old_path)
    new_path = os.path.join(shard, fn)
    if os.path.exists(new_path):
        n, e = os.path.splitext(fn); new_path = os.path.join(shard, f"{n}_副本{e}")
    if os.path.normpath(old_path) != os.path.normpath(new_path):
        try: os.makedirs(shard, exist_ok=True); shutil.move(old_path, new_path)
        except OSError: pass
    new_thumb = thumb_path_for(new_path, new_tags)
    if old_thumb and os.path.isfile(old_thumb):
        try: os.makedirs(os.path.dirname(new_thumb), exist_ok=True); shutil.move(old_thumb, new_thumb)
        except OSError: new_thumb = old_thumb
    tj, t1, t2, t3, t4 = _norm_tags(new_tags)
    conn = _connect()
    conn.execute("UPDATE videos SET path=?,tags=?,tag1=?,tag2=?,tag3=?,tag4=?,thumb=? WHERE id=?", (new_path, tj, t1, t2, t3, t4, new_thumb, vid))
    conn.commit(); conn.close()
    return True

def get_one(vid):
    conn = _connect()
    row = conn.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
    conn.close()
    return dict(row) if row else None

def get_by_hash(h):
    conn = _connect()
    row = conn.execute("SELECT * FROM videos WHERE hash=?", (h,)).fetchone()
    conn.close()
    return dict(row) if row else None

def find(page=1, limit=100, search="", tag1="", tag2="", tag3="", tag4="", media_type="", sort="newest"):
    ORDER = {"tag":"CASE tag1 WHEN '喜欢' THEN 0 WHEN '无感' THEN 1 WHEN '不喜欢' THEN 2 ELSE 3 END, tag2, tag3, tag4, id DESC", "newest":"id DESC", "name":"path ASC", "duration":"duration_min ASC", "size":"file_size DESC"}
    conn = _connect()
    sql, params = "SELECT * FROM videos WHERE 1=1", []
    for col, val in [("tag1",tag1),("tag2",tag2),("tag3",tag3),("tag4",tag4)]:
        if val and val != "全部": sql += f" AND {col}=?"; params.append(val)
    if search: sql += " AND path LIKE ?"; params.append(f"%{search}%")
    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
    offset = (page-1)*limit
    rows = conn.execute(f"{sql} ORDER BY {ORDER.get(sort, ORDER["newest"])} LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
    conn.close()
    return [dict(r) for r in rows], total

def hashes_exist(hashes, column="hash"):
    if not hashes: return set()
    conn = _connect()
    ph = ",".join("?" * len(hashes))
    rows = conn.execute(f"SELECT {column} FROM videos WHERE {column} IN ({ph})", hashes).fetchall()
    conn.close()
    return {r[0] for r in rows}

def stats():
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
