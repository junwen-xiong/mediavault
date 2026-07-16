"""
数据库备份模块 — 将 SQLite 完整导出为 JSON，方便恢复

==== 文件位置 ====
  {DATA_DIR}/{dbN}/
  ├── config.json      ← 标签元数据、阈值等配置
  ├── video.json       ← 视频完整备份
  ├── image.json       ← 图集完整备份
  ├── video.db         ← SQLite（运行时主数据源）
  └── image.db         ← SQLite

==== 格式 ====
video.json:
{
  "tags": [{"id":1,"name":"喜欢","slug":"like","color":"#00b894","icon":"❤️"}, ...],
  "videos": [
    {"id":"v20260715001","md5":"abc123","path":"F:/media/0082/v.mp4",
     "file_size":12345,"duration_min":5.2,"tags":["喜欢","3D"],
     "thumb":"D:/.../thumbs/video/0082/v.jpg",
     "added_at":"2026-07-15T12:00:00","notes":"","favorite":0}
  ]
}

==== API ====
  dump_video(lid) / dump_image(lid)      # 全量导出DB→JSON
  restore_video(lid) / restore_image(lid) # 从JSON恢复DB
"""

import os, json, sqlite3, logging

_log = logging.getLogger("backup")


def _data_dir() -> str:
    from components.library import DATA_DIR
    return DATA_DIR


def _json_path(lid: str, media_type: str) -> str:
    return os.path.join(_data_dir(), lid, f"{media_type}.json")


def _db_path(lid: str, media_type: str) -> str:
    return os.path.join(_data_dir(), lid, f"{media_type}.db")

# ══════════════════════════════════════════════════════════════
# 导出 DB → JSON
# ══════════════════════════════════════════════════════════════

# 文件结构:
#   {DATA_DIR}/{dbN}/
#   ├── tag.json        ← 全局标签库（共用）
#   ├── video.json      ← 视频元数据（含 tags 字段引用标签名）
#   └── image.json      ← 图集元数据（含 tags 字段引用标签名）


def _table_cols(conn, table: str) -> set:
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        return set()


def dump_tags(lid: str):
    """导出全局标签库到 tag.json。视频和图集共用。"""
    fp = os.path.join(_data_dir(), lid, "tag.json")
    db = _db_path(lid, "video")
    if not os.path.exists(db):
        return

    conn = sqlite3.connect(db)
    has_tag_table = "tag" in {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    tags = []
    if has_tag_table:
        for row in conn.execute("SELECT id, name, slug, color, icon FROM tag ORDER BY id"):
            tags.append({"id": row[0], "name": row[1], "slug": row[2],
                         "color": row[3], "icon": row[4]})
    conn.close()

    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(tags, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    _log.info("tag.json 已导出: %d 个标签", len(tags))


def dump_video(lid: str):
    """导出视频库完整数据到 video.json。自适应新旧列。"""
    fp = _json_path(lid, "video")
    db = _db_path(lid, "video")
    if not os.path.exists(db):
        return

    conn = sqlite3.connect(db)
    cols = _table_cols(conn, "videos")
    has_tag_table = "tag" in {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    # 构建SELECT列（自适应新旧schema）
    sel_cols = ["id"]
    id_col = "md5" if "md5" in cols else "hash"
    sel_cols.append(id_col)
    for c in ["path", "file_size", "duration_min", "thumb", "added_at"]:
        if c in cols:
            sel_cols.append(c)
    has_old_tags = "tags" in cols
    has_fav = "favorite" in cols
    has_notes = "notes" in cols
    if has_old_tags:
        sel_cols.append("tags")
    if has_notes:
        sel_cols.append("notes")
    if has_fav:
        sel_cols.append("favorite")

    sql = f"SELECT {', '.join(sel_cols)} FROM videos ORDER BY id"
    vrows = conn.execute(sql).fetchall()

    videos = []
    for row in vrows:
        rec = dict(zip(sel_cols, row))
        vtags = []
        vid_key = rec.get("md5") or rec.get("hash", "")
        if has_tag_table and vid_key:
            vtags = [r[0] for r in conn.execute(
                "SELECT t.name FROM tag t JOIN video_tag vt ON t.id=vt.tag_id WHERE vt.video_md5=? ORDER BY t.name",
                (vid_key,)).fetchall()]
        if not vtags and has_old_tags and rec.get("tags"):
            try:
                vtags = json.loads(rec["tags"]) if isinstance(rec["tags"], str) else rec["tags"]
            except Exception:
                pass

        videos.append({
            "id": rec["id"], id_col: vid_key, "path": rec.get("path", ""),
            "file_size": rec.get("file_size"), "duration_min": rec.get("duration_min"),
            "tags": vtags, "thumb": rec.get("thumb", ""),
            "added_at": rec.get("added_at", ""),
            "notes": rec.get("notes", "") if has_notes else "",
            "favorite": rec.get("favorite", 0) if has_fav else 0,
        })

    conn.close()

    data = {"videos": videos}
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    _log.info("video.json 已导出: %d 条", len(videos))


def dump_image(lid: str):
    """导出图集库完整数据到 image.json。自适应新旧列。"""
    fp = _json_path(lid, "image")
    db = _db_path(lid, "image")
    if not os.path.exists(db):
        return

    conn = sqlite3.connect(db)
    cols = _table_cols(conn, "albums")
    has_tag_table = "tag" in {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    sel_cols = ["id", "name", "path"]
    fp_col = "fingerprint" if "fingerprint" in cols else "hash"
    sel_cols.append(fp_col)
    for c in ["image_count", "file_size", "cover", "added_at"]:
        if c in cols:
            sel_cols.append(c)
    has_old_tags = "tags" in cols
    has_notes = "notes" in cols
    has_fav = "favorite" in cols
    if has_old_tags:
        sel_cols.append("tags")
    if has_notes:
        sel_cols.append("notes")
    if has_fav:
        sel_cols.append("favorite")

    sql = f"SELECT {', '.join(sel_cols)} FROM albums ORDER BY id"
    arows = conn.execute(sql).fetchall()

    albums = []
    for row in arows:
        rec = dict(zip(sel_cols, row))
        fid = rec.get("fingerprint") or rec.get("hash", "")
        atags = []
        if has_tag_table and fid:
            atags = [r[0] for r in conn.execute(
                "SELECT t.name FROM tag t JOIN album_tag at2 ON t.id=at2.tag_id WHERE at2.album_fingerprint=? ORDER BY t.name",
                (fid,)).fetchall()]
        if not atags and has_old_tags and rec.get("tags"):
            try:
                atags = json.loads(rec["tags"]) if isinstance(rec["tags"], str) else rec["tags"]
            except Exception:
                pass
        albums.append({
            "id": rec["id"], "name": rec.get("name", ""), "path": rec.get("path", ""),
            fp_col: fid,
            "image_count": rec.get("image_count", 0),
            "file_size": rec.get("file_size", 0),
            "tags": atags, "cover": rec.get("cover", ""),
            "added_at": rec.get("added_at", ""),
            "notes": rec.get("notes", "") if has_notes else "",
            "favorite": rec.get("favorite", 0) if has_fav else 0,
        })

    conn.close()

    data = {"albums": albums}
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    _log.info("image.json 已导出: %d 条", len(albums))


def dump_all(lid: str = ""):
    """导出标签+视频+图集到 JSON。"""
    if not lid:
        from components.library import current_id
        lid = current_id()
    if not lid:
        return
    try:
        dump_tags(lid)
    except Exception as e:
        _log.error("导出 tag.json 失败: %s", e)
    try:
        dump_video(lid)
    except Exception as e:
        _log.error("导出 video.json 失败: %s", e)
    try:
        dump_image(lid)
    except Exception as e:
        _log.error("导出 image.json 失败: %s", e)

# ══════════════════════════════════════════════════════════════
# 恢复 JSON → DB
# ══════════════════════════════════════════════════════════════


def restore_video(lid: str) -> int:
    """从 video.json 恢复视频库。返回恢复的记录数。"""
    fp = _json_path(lid, "video")
    if not os.path.exists(fp):
        _log.warning("video.json 不存在: %s", fp)
        return 0

    with open(fp, "r", encoding="utf-8") as f:
        data = json.load(f)

    db = _db_path(lid, "video")
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    # 清空旧数据
    conn.execute("DELETE FROM video_tag")
    conn.execute("DELETE FROM videos")
    conn.execute("DELETE FROM tag")

    # 恢复标签
    tag_map = {}  # old_id → new_id
    for t in data.get("tags", []):
        cur = conn.execute(
            "INSERT INTO tag(name, slug, color, icon) VALUES(?,?,?,?)",
            (t["name"], t["slug"], t.get("color", "#636e72"), t.get("icon", "")))
        tag_map[t["id"]] = cur.lastrowid
        t["new_id"] = cur.lastrowid
    conn.commit()

    # 恢复视频 + 标签关联
    count = 0
    for v in data.get("videos", []):
        try:
            conn.execute("""
                INSERT OR IGNORE INTO videos(id, md5, path, file_size, duration_min, thumb, added_at, notes, favorite)
                VALUES(?,?,?,?,?,?,?,?,?)
            """, (v["id"], v["md5"], v["path"],
                  v.get("file_size"), v.get("duration_min"),
                  v.get("thumb", ""), v.get("added_at", ""),
                  v.get("notes", ""), v.get("favorite", 0)))
            # 恢复标签关联（按标签名匹配）
            for tname in v.get("tags", []):
                trow = conn.execute("SELECT id FROM tag WHERE name=?", (tname,)).fetchone()
                if trow:
                    conn.execute(
                        "INSERT OR IGNORE INTO video_tag(video_md5, tag_id) VALUES(?,?)",
                        (v["md5"], trow[0]))
            count += 1
        except Exception as e:
            _log.warning("恢复视频失败 %s: %s", v.get("id", "?"), e)

    conn.commit()
    conn.close()
    _log.info("video.json 恢复完成: %d 条", count)
    return count


def restore_image(lid: str) -> int:
    """从 image.json 恢复图集库。返回恢复的记录数。"""
    fp = _json_path(lid, "image")
    if not os.path.exists(fp):
        _log.warning("image.json 不存在: %s", fp)
        return 0

    with open(fp, "r", encoding="utf-8") as f:
        data = json.load(f)

    db = _db_path(lid, "image")
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    conn.execute("DELETE FROM album_tag")
    conn.execute("DELETE FROM albums")
    conn.execute("DELETE FROM tag")

    for t in data.get("tags", []):
        conn.execute(
            "INSERT INTO tag(name, slug, color, icon) VALUES(?,?,?,?)",
            (t["name"], t["slug"], t.get("color", "#636e72"), t.get("icon", "")))

    conn.commit()

    count = 0
    for a in data.get("albums", []):
        try:
            conn.execute("""
                INSERT OR IGNORE INTO albums(id, name, path, fingerprint, image_count, file_size, cover, added_at, notes, favorite)
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (a["id"], a["name"], a["path"], a["fingerprint"],
                  a.get("image_count", 0), a.get("file_size", 0),
                  a.get("cover", ""), a.get("added_at", ""),
                  a.get("notes", ""), a.get("favorite", 0)))
            for tname in a.get("tags", []):
                trow = conn.execute("SELECT id FROM tag WHERE name=?", (tname,)).fetchone()
                if trow:
                    conn.execute(
                        "INSERT OR IGNORE INTO album_tag(album_fingerprint, tag_id) VALUES(?,?)",
                        (a["fingerprint"], trow[0]))
            count += 1
        except Exception as e:
            _log.warning("恢复图集失败 %s: %s", a.get("id", "?"), e)

    conn.commit()
    conn.close()
    _log.info("image.json 恢复完成: %d 条", count)
    return count


def restore_all(lid: str) -> dict:
    """从 JSON 恢复全部数据。返回 {video: N, image: M}。"""
    return {
        "video": restore_video(lid),
        "image": restore_image(lid),
    }
