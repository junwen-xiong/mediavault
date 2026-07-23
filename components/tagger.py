"""
标签管理模块 v3 — SQLModel 扁平多对多标签 CRUD

==== 标签模型 ====
  video.db → VideoTag   image.db → ImageTag  （两张物理独立的 tag 表，结构一致）
  视频-标签关联: VideoTagLink(video_md5, tag_id)
  图集-标签关联: AlbumTagLink(album_fingerprint, tag_id)

==== API ====
  tag_create(name, slug, color, icon) → dict
  tag_delete(tag_id)
  tag_find_or_create(name) → dict
  tag_list() → list[dict]
  tag_search(query) → list[dict]
  tag_update(tag_id, **kw)
  tag_get(name) → dict | None
  get_tags_for_video(md5) → list[dict]
  get_tags_for_album(fp) → list[dict]
  set_tags_for_video(md5, tag_names)
  set_tags_for_album(fp, tag_names)
  tag_usage_stats() → dict
  merge_tags(old_name, new_name)
"""

import os, json, logging, re, hashlib
from typing import Optional
from collections import defaultdict

from components.models import VideoTag, ImageTag, VideoTagLink, AlbumTagLink
from components.database.session import get_session

_log = logging.getLogger("tagger")


def _auto_color(name: str) -> str:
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
    h = int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % 360
    return f"hsl({h}, 60%, 55%)"


def _auto_slug(name: str) -> str:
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
# 标签 CRUD
# ══════════════════════════════════════════════════════════════

def tag_create(name: str, slug: str = "", color: str = "",
               icon: str = "", tag_type: str = "user") -> dict:
    """创建新标签。同时写入 video.db 和 image.db 的 tag 表。"""
    slug = slug or _auto_slug(name)
    color = color or _auto_color(name)

    for db_type in ("video", "image"):
        TagCls = VideoTag if db_type == "video" else ImageTag
        with get_session(db_type) as session:
            existing = session.exec(
                __import__("sqlmodel").select(TagCls).where(TagCls.name == name)
            ).first()
            if existing:
                # 自动标签可升级已有标签类型
                if tag_type == "technical" and existing.tag_type != "technical":
                    existing.tag_type = "technical"
                    session.add(existing)
                    session.commit()
                continue
            tag = TagCls(name=name, slug=slug, color=color, icon=icon,
                         tag_type=tag_type)
            session.add(tag)
            session.commit()

    _log.info("标签已创建: %s (slug=%s)", name, slug)
    return tag_get(name) or {"name": name, "slug": slug, "color": color, "icon": icon}


def tag_delete(tag_id: int):
    """删除标签本体（高危操作，仅桌面端）。先清关联再删标签。"""
    from sqlmodel import select as _s

    for db_type, TagCls, LinkCls in [
        ("video", VideoTag, VideoTagLink),
        ("image", ImageTag, AlbumTagLink),
    ]:
        with get_session(db_type) as session:
            # 先删所有关联
            links = session.exec(_s(LinkCls).where(LinkCls.tag_id == tag_id)).all()
            for link in links:
                session.delete(link)
            session.flush()
            # 再删标签本体
            tag = session.get(TagCls, tag_id)
            if tag:
                session.delete(tag)
            session.commit()
    _log.warning("标签已删除: id=%s", tag_id)


def tag_find_or_create(name: str, tag_type: str = "user") -> dict:
    """查找标签，不存在则自动创建。tag_type 用于自动标签。"""
    t = tag_get(name)
    if t:
        return t
    return tag_create(name, tag_type=tag_type)


def tag_get(name: str) -> Optional[dict]:
    """按名称获取标签（从 video.db 的 tag 表查）。"""
    with get_session("video") as session:
        from sqlmodel import select as _s
        tag = session.exec(
            _s(VideoTag).where(VideoTag.name == name)
        ).first()
        if tag:
            return {"id": tag.id, "name": tag.name, "slug": tag.slug,
                    "color": tag.color, "icon": tag.icon,
                    "tag_type": tag.tag_type}
    return None


def tag_list(exclude_technical: bool = True) -> list[dict]:
    """所有标签列表，含使用计数。exclude_technical 默认隐藏自动生成标签。"""
    stats = tag_usage_stats()
    with get_session("video") as session:
        from sqlmodel import select as _s
        stmt = _s(VideoTag).order_by(VideoTag.name)
        if exclude_technical:
            stmt = stmt.where(VideoTag.tag_type != "technical")
        tags = session.exec(stmt).all()
        return [
            {"id": t.id, "name": t.name, "slug": t.slug,
             "color": t.color, "icon": t.icon,
             "tag_type": t.tag_type,
             "count": stats.get(t.name, {}).get("total", 0)}
            for t in tags
        ]


def tag_search(query: str) -> list[dict]:
    """模糊搜索标签（按名称或slug）。"""
    with get_session("video") as session:
        from sqlmodel import select as _s, or_ as _or
        pattern = f"%{query}%"
        tags = session.exec(
            _s(VideoTag).where(
                _or(VideoTag.name.contains(query),
                    VideoTag.slug.contains(query))
            ).order_by(VideoTag.name)
        ).all()
        return [
            {"id": t.id, "name": t.name, "slug": t.slug,
             "color": t.color, "icon": t.icon}
            for t in tags
        ]


def tag_update(tag_id: int, **kwargs):
    """更新标签元数据（同步到两个库）。"""
    allowed = {"name", "slug", "color", "icon"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return

    for db_type, TagCls in [("video", VideoTag), ("image", ImageTag)]:
        with get_session(db_type) as session:
            tag = session.get(TagCls, tag_id)
            if tag:
                for k, v in updates.items():
                    setattr(tag, k, v)
                session.add(tag)
                session.commit()


# ══════════════════════════════════════════════════════════════
# 素材-标签关联（委托给 database 模块）
# ══════════════════════════════════════════════════════════════

def get_tags_for_video(md5: str) -> list[dict]:
    from components.database.video import get_tags
    return get_tags(md5)


def get_tags_for_album(fp_print: str) -> list[dict]:
    from components.database.image import get_tags
    return get_tags(fp_print)


def set_tags_for_video(md5: str, tag_names: list[str],
                        tag_type: str = "user"):
    from components.database.video import set_tags
    set_tags(md5, tag_names, tag_type=tag_type)


def set_tags_for_album(fp_print: str, tag_names: list[str],
                        tag_type: str = "user"):
    from components.database.image import set_tags
    set_tags(fp_print, tag_names, tag_type=tag_type)


# ══════════════════════════════════════════════════════════════
# 使用统计
# ══════════════════════════════════════════════════════════════

def tag_usage_stats() -> dict:
    """统计每个标签在视频和图集中的使用次数。"""
    from sqlmodel import select as _s, func

    stats = defaultdict(lambda: {"videos": 0, "albums": 0, "total": 0})

    try:
        with get_session("video") as session:
            stmt = (
                _s(VideoTag.name, func.count().label("cnt"))
                .join(VideoTagLink, VideoTag.id == VideoTagLink.tag_id)
                .group_by(VideoTag.name)
            )
            for name, cnt in session.exec(stmt).all():
                stats[name]["videos"] = cnt
                stats[name]["total"] += cnt
    except Exception as e:
        _log.warning("视频标签统计失败: %s", e)

    try:
        with get_session("image") as session:
            stmt = (
                _s(ImageTag.name, func.count().label("cnt"))
                .join(AlbumTagLink, ImageTag.id == AlbumTagLink.tag_id)
                .group_by(ImageTag.name)
            )
            for name, cnt in session.exec(stmt).all():
                stats[name]["albums"] = cnt
                stats[name]["total"] += cnt
    except Exception as e:
        _log.warning("图集标签统计失败: %s", e)

    return dict(stats)


# ══════════════════════════════════════════════════════════════
# 合并标签
# ══════════════════════════════════════════════════════════════

def merge_tags(old_name: str, new_name: str):
    """合并标签：将 old_name 的全部引用替换为 new_name，完成后删除旧标签。"""
    old = tag_get(old_name)
    new = tag_find_or_create(new_name)
    if not old or not new:
        return
    old_id, new_id = old["id"], new["id"]

    # video.db
    with get_session("video") as session:
        links = session.exec(
            __import__("sqlmodel").select(VideoTagLink).where(
                VideoTagLink.tag_id == old_id)
        ).all()
        for link in links:
            # insert new if not exists
            existing = session.get(VideoTagLink, (link.video_md5, new_id))
            if not existing:
                session.add(VideoTagLink(video_md5=link.video_md5, tag_id=new_id))
            session.delete(link)
        old_tag = session.get(VideoTag, old_id)
        if old_tag:
            session.delete(old_tag)
        session.commit()

    # image.db
    with get_session("image") as session:
        links = session.exec(
            __import__("sqlmodel").select(AlbumTagLink).where(
                AlbumTagLink.tag_id == old_id)
        ).all()
        for link in links:
            existing = session.get(AlbumTagLink, (link.album_fingerprint, new_id))
            if not existing:
                session.add(AlbumTagLink(album_fingerprint=link.album_fingerprint, tag_id=new_id))
            session.delete(link)
        old_tag = session.get(ImageTag, old_id)
        if old_tag:
            session.delete(old_tag)
        session.commit()

    _log.info("标签合并完成: %s → %s", old_name, new_name)


# ══════════════════════════════════════════════════════════════
# 时长/张数判定（纯配置，不涉及 DB）
# ══════════════════════════════════════════════════════════════

DEFAULT_DURATION = {
    "AI制作": "2min", "传统CG": "30min", "实拍": "20min", "后期特效": "20min",
}

IMAGE_SCALE_DEFAULT = {"漫画": "50", "写真": "80", "cosplay": "30"}


def _config_path() -> str:
    from components.library import DATA_DIR, current_id
    return os.path.join(DATA_DIR, current_id(), "config.json")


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
