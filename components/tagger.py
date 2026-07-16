"""
标签管理模块 v3 — 扁平多对多标签 CRUD

==== 标签模型 ====
  全局标签表 tag: id, name, slug, color, icon, created_at
  视频-标签关联: video_tag(video_md5, tag_id)
  图集-标签关联: album_tag(album_fingerprint, tag_id)

==== 权限模型 ====
  桌面端: 创建/删除/编辑/合并标签
  Web端:  创建标签 / 给素材打标签 / 解绑标签（不能删除标签本体）

==== API ====
  tag_create(name, slug, color, icon) → dict     # 创建标签
  tag_delete(tag_id)                               # 删除标签（高危）
  tag_find_or_create(name) → dict                  # 查找或创建（日常使用）
  tag_list() → list[dict]                          # 所有标签含使用计数
  tag_search(query) → list[dict]                   # 模糊搜索
  tag_update(tag_id, **kw)                         # 更新元数据
  tag_get(name) → dict | None                      # 按名取标签
  get_tags_for_video(md5) → list[dict]             # 视频的标签
  get_tags_for_album(fp) → list[dict]              # 图集的标签
  set_tags_for_video(md5, tag_names)               # 设置视频标签
  set_tags_for_album(fp, tag_names)                # 设置图集标签
  tag_usage_stats() → dict                         # 使用统计
  merge_tags(old_name, new_name)                   # 合并标签

==== 辅助 ====
  _auto_slug(name) → str                           # 自动生成slug
  duration_tag(minutes, production) → str          # 时长判定（可选辅助）
  image_scale_tag(count, category) → str           # 图集张数判定（可选辅助）
"""

import os, json, sqlite3, logging, re
from typing import Optional

_log = logging.getLogger("tagger")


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

# ══════════════════════════════════════════════════════════════
# 标签 CRUD
# ══════════════════════════════════════════════════════════════


def tag_create(name: str, slug: str = "", color: str = "",
               icon: str = "") -> dict:
    """创建新标签。slug/color 为空则自动生成。"""
    slug = slug or _auto_slug(name)
    color = color or _auto_color(name)
    # 写入两个库的 tag 表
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
    _log.info("标签已创建: %s (slug=%s)", name, slug)
    return tag_get(name) or {"name": name, "slug": slug, "color": color, "icon": icon}


def tag_delete(tag_id: int):
    """删除标签本体（高危操作，仅桌面端）。关联自动级联删除。"""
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


def tag_find_or_create(name: str) -> dict:
    """查找标签，不存在则自动创建。日常打标签的主入口。"""
    t = tag_get(name)
    if t:
        return t
    return tag_create(name)


def tag_get(name: str) -> Optional[dict]:
    """按名称获取标签。"""
    fp = _db_path("video")
    if not os.path.exists(fp):
        return None
    conn = sqlite3.connect(fp)
    row = conn.execute(
        "SELECT id, name, slug, color, icon FROM tag WHERE name=?",
        (name,)).fetchone()
    conn.close()
    if row:
        return {"id": row[0], "name": row[1], "slug": row[2],
                "color": row[3], "icon": row[4]}
    return None


def tag_list() -> list[dict]:
    """所有标签列表，含使用计数。"""
    cid = _current_id()
    if not cid:
        return []
    stats = tag_usage_stats()
    fp = _db_path("video")
    if not os.path.exists(fp):
        return []
    conn = sqlite3.connect(fp)
    try:
        rows = conn.execute(
            "SELECT id, name, slug, color, icon FROM tag ORDER BY name").fetchall()
    except Exception:
        conn.close()
        return []
    conn.close()
    return [{"id": r[0], "name": r[1], "slug": r[2], "color": r[3],
             "icon": r[4],
             "count": stats.get(r[1], {}).get("total", 0)}
            for r in rows]


def tag_search(query: str) -> list[dict]:
    """模糊搜索标签（按名称或slug）。"""
    fp = _db_path("video")
    if not os.path.exists(fp):
        return []
    conn = sqlite3.connect(fp)
    pattern = f"%{query}%"
    rows = conn.execute(
        "SELECT id, name, slug, color, icon FROM tag "
        "WHERE name LIKE ? OR slug LIKE ? ORDER BY name",
        (pattern, pattern)).fetchall()
    conn.close()
    return [{"id": r[0], "name": r[1], "slug": r[2], "color": r[3], "icon": r[4]}
            for r in rows]


def tag_update(tag_id: int, **kwargs):
    """更新标签元数据。"""
    allowed = {"name", "slug", "color", "icon"}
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

# ══════════════════════════════════════════════════════════════
# 素材-标签关联
# ══════════════════════════════════════════════════════════════


def get_tags_for_video(md5: str) -> list[dict]:
    from components.database.video import get_tags
    return get_tags(md5)

def get_tags_for_album(fp_print: str) -> list[dict]:
    from components.database.image import get_tags
    return get_tags(fp_print)

def set_tags_for_video(md5: str, tag_names: list[str]):
    from components.database.video import set_tags
    set_tags(md5, tag_names)

def set_tags_for_album(fp_print: str, tag_names: list[str]):
    from components.database.image import set_tags
    set_tags(fp_print, tag_names)


def tag_usage_stats() -> dict:
    """统计每个标签在视频和图集中的使用次数。

    Returns:
        {name: {"videos": N, "albums": M, "total": N+M}}
    """
    from collections import defaultdict
    stats = defaultdict(lambda: {"videos": 0, "albums": 0, "total": 0})

    try:
        # 视频
        vfp = _db_path("video")
        if os.path.exists(vfp):
            conn = sqlite3.connect(vfp)
            rows = conn.execute("""
                SELECT t.name, COUNT(*)
                FROM tag t JOIN video_tag vt ON t.id = vt.tag_id
                GROUP BY t.name
            """).fetchall()
            conn.close()
            for name, cnt in rows:
                stats[name]["videos"] = cnt
                stats[name]["total"] += cnt

        # 图集
        ifp = _db_path("image")
        if os.path.exists(ifp):
            conn = sqlite3.connect(ifp)
            rows = conn.execute("""
                SELECT t.name, COUNT(*)
                FROM tag t JOIN album_tag at2 ON t.id = at2.tag_id
                GROUP BY t.name
            """).fetchall()
            conn.close()
            for name, cnt in rows:
                stats[name]["albums"] = cnt
                stats[name]["total"] += cnt
    except Exception as e:
        _log.warning("标签使用统计失败: %s", e)

    return dict(stats)


def merge_tags(old_name: str, new_name: str):
    """合并标签：将 old_name 的全部引用替换为 new_name。

    视频和图集库均处理。完成后删除旧标签。
    """
    old = tag_get(old_name)
    new = tag_find_or_create(new_name)
    if not old or not new:
        return
    old_id, new_id = old["id"], new["id"]

    for db_type, join_table, fk_col in [
        ("video", "video_tag", "video_md5"),
        ("image", "album_tag", "album_fingerprint"),
    ]:
        fp = _db_path(db_type)
        if not os.path.exists(fp):
            continue
        conn = sqlite3.connect(fp)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        # 更新已存在(new)或已存在(old)但未存在(new)的关联
        conn.execute(f"""
            INSERT OR IGNORE INTO {join_table}({fk_col}, tag_id)
            SELECT {fk_col}, ? FROM {join_table} WHERE tag_id=?
        """, (new_id, old_id))
        conn.execute(f"DELETE FROM {join_table} WHERE tag_id=?", (old_id,))
        conn.commit()
        # 删除旧标签
        conn.execute("DELETE FROM tag WHERE id=?", (old_id,))
        conn.commit()
        conn.close()

    _log.info("标签合并完成: %s → %s", old_name, new_name)

# ══════════════════════════════════════════════════════════════
# 辅助
# ══════════════════════════════════════════════════════════════


def _auto_color(name: str) -> str:
    """为新标签分配一个好颜色（避免灰扑扑）"""
    _color_map = {
        "横屏": "#60a5fa", "竖屏": "#fd79a8",
        "喜欢": "#00b894", "无感": "#636e72", "不喜欢": "#e17055", "垃圾": "#d63031",
        "真人": "#60a5fa", "2D": "#a29bfe", "3D": "#fdcb6e",
        "AI制作": "#e17055", "传统CG": "#00b894", "实拍": "#0984e3",
        "后期特效": "#6c5ce7", "VAM": "#fd79a8",
        "漫画": "#e9a040", "写真": "#ff7675", "cosplay": "#a29bfe",
    }
    if name in _color_map:
        return _color_map[name]
    # 没匹配的用 HSL 根据 name hash 生成个性颜色
    import hashlib
    h = int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % 360
    return f"hsl({h}, 60%, 55%)"


def _auto_slug(name: str) -> str:
    """根据中文标签名自动生成英文 slug。"""
    _builtin = {
        "喜欢": "like", "无感": "neutral", "不喜欢": "dislike", "垃圾": "trash",
        "真人": "real", "2D": "2d", "3D": "3d",
        "AI制作": "ai", "传统CG": "cg", "实拍": "live", "后期特效": "vfx",
        "VAM": "vam", "漫画": "manga", "写真": "photo", "cosplay": "cosplay",
        "横屏": "landscape", "竖屏": "portrait",
    }
    slug = _builtin.get(name, "")
    if slug:
        return slug
    if name.isascii():
        return name.lower().replace(" ", "-")
    return name


# ══════════════════════════════════════════════════════════════
# 时长/张数判定（可选辅助，不强制）
# ══════════════════════════════════════════════════════════════

DEFAULT_DURATION = {
    "AI制作": "2min", "传统CG": "30min", "实拍": "20min", "后期特效": "20min",
}

IMAGE_SCALE_DEFAULT = {"漫画": "50", "写真": "80", "cosplay": "30"}


def _config_path() -> str:
    return os.path.join(_data_dir(), _current_id(), "config.json")


def _load_config() -> dict:
    fp = _config_path()
    if os.path.exists(fp):
        with open(fp, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_config(config: dict):
    fp = _config_path()
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def load_duration() -> dict:
    cfg = _load_config().get("duration_config", {})
    return cfg if cfg else dict(DEFAULT_DURATION)


def save_duration(config: dict):
    cfg = _load_config()
    cfg["duration_config"] = config
    _save_config(cfg)


def duration_tag(minutes: float, production: str = "default") -> str:
    dur = load_duration()
    threshold_str = dur.get(production, "3min")
    try:
        threshold = float(str(threshold_str).replace("min", ""))
    except (ValueError, AttributeError):
        threshold = 3
    return "短" if minutes <= threshold else "长"


def load_image_scale() -> dict:
    cfg = _load_config().get("image_scale_config", {})
    return cfg if cfg else dict(IMAGE_SCALE_DEFAULT)


def save_image_scale(config: dict):
    cfg = _load_config()
    cfg["image_scale_config"] = config
    _save_config(cfg)


def image_scale_tag(image_count: int, category: str = "default") -> str:
    config = load_image_scale()
    threshold_str = config.get(category, "50")
    try:
        threshold = int(threshold_str)
    except (ValueError, AttributeError):
        threshold = 50
    return "短" if image_count <= threshold else "长"
