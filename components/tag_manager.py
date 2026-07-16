"""
标签管理组件 — 纯数据层，零UI依赖，供桌面端和Web端共用

==== API ====
  list_all() → list[dict]              # 全部标签含使用统计
  search(query) → list[dict]           # 模糊搜索
  create(name, slug, color, icon) → dict  # 新建（slug/color/icon有默认值）
  update(tag_id, **kw)                  # 更新元数据
  delete(tag_id)                        # 删除标签（解绑所有关联）
  merge(old_name, new_name)             # 合并标签
  stats() → dict                        # {total, video_count, image_count, tags: [...]}
  export_json(path)                     # 导出到JSON文件
  import_json(path) → int              # 从JSON导入，返回导入数
"""

import os, json, sqlite3, logging

_log = logging.getLogger("tag_manager")


def _data_dir() -> str:
    from components.library import DATA_DIR
    return DATA_DIR


def _current_id() -> str:
    from components.library import current_id
    return current_id()


def _db_path(db_type: str = "video") -> str:
    cid = _current_id()
    if not cid:
        return ""
    return os.path.join(_data_dir(), cid, f"{db_type}.db")


def _connect(db_type: str = "video") -> sqlite3.Connection:
    fp = _db_path(db_type)
    if not fp:
        raise RuntimeError("No library selected")
    conn = sqlite3.connect(fp, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn

# ══════════════════════════════════════════════════════════════
# 查询
# ══════════════════════════════════════════════════════════════


def list_all() -> list[dict]:
    """全部标签，含视频和图集使用计数。"""
    conn = _connect("video")
    rows = conn.execute("""
        SELECT t.id, t.name, t.slug, t.color, t.icon,
               (SELECT COUNT(*) FROM video_tag vt WHERE vt.tag_id = t.id) AS video_count
        FROM tag t ORDER BY t.name
    """).fetchall()
    conn.close()

    # 视频计数
    video_counts = {r["name"]: r["video_count"] or 0 for r in rows}

    # 图集计数（从 image.db 读取）
    album_counts = {}
    try:
        img_conn = _connect("image")
        img_rows = img_conn.execute("""
            SELECT t.name, COUNT(*) FROM tag t
            JOIN album_tag at2 ON t.id = at2.tag_id GROUP BY t.name
        """).fetchall()
        img_conn.close()
        album_counts = {r[0]: r[1] for r in img_rows}
    except Exception:
        pass

    result = []
    for r in rows:
        name = r["name"]
        vc = video_counts.get(name, 0)
        ac = album_counts.get(name, 0)
        result.append({
            "id": r["id"], "name": name, "slug": r["slug"],
            "color": r["color"], "icon": r["icon"],
            "video_count": vc, "album_count": ac,
            "total_count": vc + ac,
        })
    return result


def search(query: str) -> list[dict]:
    """模糊搜索标签（按名称或slug）。"""
    all_tags = list_all()
    q = query.strip().lower()
    if not q:
        return all_tags
    return [t for t in all_tags if q in t["name"].lower() or q in t.get("slug", "").lower()]


def get_by_name(name: str) -> dict | None:
    """按名称获取单个标签。"""
    conn = _connect("video")
    row = conn.execute("SELECT id, name, slug, color, icon FROM tag WHERE name=?", (name,)).fetchone()
    conn.close()
    if row:
        return {"id": row["id"], "name": row["name"], "slug": row["slug"],
                "color": row["color"], "icon": row["icon"]}
    return None

# ══════════════════════════════════════════════════════════════
# 增删改
# ══════════════════════════════════════════════════════════════


def create(name: str, slug: str = "", color: str = "#636e72", icon: str = "") -> dict:
    """创建新标签，写入video.db和image.db的tag表。"""
    from components.tagger import _auto_slug
    slug = slug or _auto_slug(name)

    for db_type in ("video", "image"):
        fp = _db_path(db_type)
        if os.path.exists(fp):
            conn = sqlite3.connect(fp)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                "INSERT OR IGNORE INTO tag(name, slug, color, icon) VALUES(?,?,?,?)",
                (name, slug, color, icon))
            conn.commit()
            conn.close()

    _log.info("标签已创建: %s (slug=%s, color=%s)", name, slug, color)
    return {"name": name, "slug": slug, "color": color, "icon": icon}


def update(tag_id: int, **kwargs):
    """更新标签元数据（slug/color/icon）。name不可通过此方法修改。"""
    allowed = {"slug", "color", "icon"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return

    for db_type in ("video", "image"):
        fp = _db_path(db_type)
        if os.path.exists(fp):
            conn = sqlite3.connect(fp)
            conn.execute("PRAGMA journal_mode=WAL")
            sets = ", ".join(f"{k}=?" for k in updates)
            vals = list(updates.values()) + [tag_id]
            conn.execute(f"UPDATE tag SET {sets} WHERE id=?", vals)
            conn.commit()
            conn.close()

    _log.info("标签已更新: id=%s %s", tag_id, updates)


def delete(tag_id: int):
    """删除标签。外键级联自动清理 video_tag 和 album_tag 关联。"""
    for db_type in ("video", "image"):
        fp = _db_path(db_type)
        if os.path.exists(fp):
            conn = sqlite3.connect(fp)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("DELETE FROM tag WHERE id=?", (tag_id,))
            conn.commit()
            conn.close()

    _log.warning("标签已删除: id=%s", tag_id)

# ══════════════════════════════════════════════════════════════
# 合并
# ══════════════════════════════════════════════════════════════


def merge(old_name: str, new_name: str):
    """将 old_name 的全部引用合并到 new_name，删除旧标签。"""
    from components.tagger import merge_tags
    merge_tags(old_name, new_name)
    _log.info("标签合并: %s → %s", old_name, new_name)

# ══════════════════════════════════════════════════════════════
# 统计
# ══════════════════════════════════════════════════════════════


def stats() -> dict:
    """标签使用统计。"""
    from components.tagger import tag_usage_stats as _tus
    s = _tus()
    total = len(s)
    v_total = sum(v["videos"] for v in s.values())
    a_total = sum(v["albums"] for v in s.values())
    return {
        "tag_count": total,
        "video_bindings": v_total,
        "album_bindings": a_total,
        "total_bindings": v_total + a_total,
    }

# ══════════════════════════════════════════════════════════════
# 导入导出
# ══════════════════════════════════════════════════════════════


def export_json(path: str):
    """导出所有标签到JSON文件。"""
    tags = list_all()
    # 移除内部计数字段
    clean = [{"name": t["name"], "slug": t["slug"],
              "color": t["color"], "icon": t["icon"]}
             for t in tags]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"tags": clean}, f, ensure_ascii=False, indent=2)
    _log.info("标签已导出: %s (%d个)", path, len(clean))


def import_json(path: str) -> int:
    """从JSON文件导入标签。返回新增数量。"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    tags = data.get("tags", [])
    count = 0
    for t in tags:
        if not t.get("name"):
            continue
        create(t["name"], t.get("slug", ""), t.get("color", "#636e72"), t.get("icon", ""))
        count += 1

    _log.info("标签已导入: %s (%d个)", path, count)
    return count
