"""
标签管理组件 — SQLModel 版，零UI依赖，供桌面端和Web端共用

==== API ====
  list_all() → list[dict]
  search(query) → list[dict]
  create(name, slug, color, icon) → dict
  update(tag_id, **kw)
  delete(tag_id)
  merge(old_name, new_name)
  stats() → dict
  export_json(path)
  import_json(path) → int
"""

import os, json, logging

_log = logging.getLogger("tag_manager")

from components.models import VideoTag, ImageTag, VideoTagLink, AlbumTagLink
from components.database.session import get_session
from sqlmodel import select, func, or_


def list_all() -> list[dict]:
    """全部标签含使用统计。"""
    stats_data = _compute_stats()
    with get_session("video") as session:
        tags = session.exec(select(VideoTag).order_by(VideoTag.name)).all()
        return [
            {"id": t.id, "name": t.name, "slug": t.slug,
             "color": t.color, "icon": t.icon,
             "count": stats_data.get(t.name, {}).get("total", 0)}
            for t in tags
        ]


def search(query: str) -> list[dict]:
    """模糊搜索。"""
    with get_session("video") as session:
        tags = session.exec(
            select(VideoTag).where(
                or_(VideoTag.name.contains(query),
                    VideoTag.slug.contains(query))
            ).order_by(VideoTag.name)
        ).all()
        return [
            {"id": t.id, "name": t.name, "slug": t.slug,
             "color": t.color, "icon": t.icon}
            for t in tags
        ]


def create(name: str, slug: str = "", color: str = "", icon: str = "") -> dict:
    """新建标签（同时写入两个库）。"""
    from components.tagger import _auto_slug, _auto_color
    slug = slug or _auto_slug(name)
    color = color or _auto_color(name)

    for db_type, TagCls in [("video", VideoTag), ("image", ImageTag)]:
        with get_session(db_type) as session:
            existing = session.exec(
                select(TagCls).where(TagCls.name == name)
            ).first()
            if existing:
                continue
            session.add(TagCls(name=name, slug=slug, color=color, icon=icon))
            session.commit()

    _log.info("标签已创建: %s", name)
    return _get_by_name(name) or {"name": name, "slug": slug, "color": color, "icon": icon}


def update(tag_id: int, **kw):
    """更新标签元数据。"""
    allowed = {"name", "slug", "color", "icon"}
    updates = {k: v for k, v in kw.items() if k in allowed}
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


def delete(tag_id: int):
    """删除标签（先清关联再删标签）。"""
    for db_type, TagCls, LinkCls in [
        ("video", VideoTag, VideoTagLink),
        ("image", ImageTag, AlbumTagLink),
    ]:
        with get_session(db_type) as session:
            links = session.exec(
                select(LinkCls).where(LinkCls.tag_id == tag_id)
            ).all()
            for link in links:
                session.delete(link)
            session.flush()
            tag = session.get(TagCls, tag_id)
            if tag:
                session.delete(tag)
            session.commit()
    _log.warning("标签已删除: id=%s", tag_id)


def merge(old_name: str, new_name: str):
    """合并标签：将 old_name 的全部引用替换为 new_name。"""
    old = _get_by_name(old_name)
    new = _get_by_name(new_name)
    if not old or not new:
        return
    old_id, new_id = old["id"], new["id"]

    with get_session("video") as session:
        links = session.exec(
            select(VideoTagLink).where(VideoTagLink.tag_id == old_id)
        ).all()
        for link in links:
            existing = session.get(VideoTagLink, (link.video_md5, new_id))
            if not existing:
                session.add(VideoTagLink(video_md5=link.video_md5, tag_id=new_id))
            session.delete(link)
        old_tag = session.get(VideoTag, old_id)
        if old_tag:
            session.delete(old_tag)
        session.commit()

    with get_session("image") as session:
        links = session.exec(
            select(AlbumTagLink).where(AlbumTagLink.tag_id == old_id)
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


def stats() -> dict:
    """标签使用统计。"""
    s = _compute_stats()
    return {
        "total": len(s),
        "video_count": sum(1 for v in s.values() if v.get("videos", 0) > 0),
        "image_count": sum(1 for v in s.values() if v.get("albums", 0) > 0),
        "tags": [
            {"name": name, **counts}
            for name, counts in sorted(s.items(), key=lambda x: -x[1].get("total", 0))
        ],
    }


def export_json(path: str):
    """导出标签到 JSON 文件。"""
    all_tags = list_all()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(all_tags, f, ensure_ascii=False, indent=2)
    _log.info("标签已导出: %s (%d 个)", path, len(all_tags))


def import_json(path: str) -> int:
    """从 JSON 导入标签。返回导入数。"""
    if not os.path.exists(path):
        return 0
    with open(path, "r", encoding="utf-8") as f:
        tags_list = json.load(f)
    count = 0
    for t in tags_list:
        create(t.get("name", ""), t.get("slug", ""),
               t.get("color", ""), t.get("icon", ""))
        count += 1
    _log.info("标签已导入: %s (%d 个)", path, count)
    return count


# ══════════════════════════════════════════════════════════════
# 内部
# ══════════════════════════════════════════════════════════════

def _get_by_name(name: str) -> dict | None:
    with get_session("video") as session:
        tag = session.exec(
            select(VideoTag).where(VideoTag.name == name)
        ).first()
        if tag:
            return {"id": tag.id, "name": tag.name, "slug": tag.slug,
                    "color": tag.color, "icon": tag.icon}
    return None


def _compute_stats() -> dict:
    from collections import defaultdict
    stats = defaultdict(lambda: {"videos": 0, "albums": 0, "total": 0})
    try:
        with get_session("video") as session:
            stmt = (
                select(VideoTag.name, func.count().label("cnt"))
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
                select(ImageTag.name, func.count().label("cnt"))
                .join(AlbumTagLink, ImageTag.id == AlbumTagLink.tag_id)
                .group_by(ImageTag.name)
            )
            for name, cnt in session.exec(stmt).all():
                stats[name]["albums"] = cnt
                stats[name]["total"] += cnt
    except Exception as e:
        _log.warning("图集标签统计失败: %s", e)
    return dict(stats)
