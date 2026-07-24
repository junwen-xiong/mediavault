"""
Series database module — SQLModel 系列 CRUD。

video.db → video_series    image.db → image_series
跨类型操作（列表/重命名/删除）同时查询两个库。
"""

import logging
from typing import Optional

from sqlmodel import select, func

from components.models import (
    VideoSeriesItem, ImageSeriesItem, Video, Album,
)
from components.database.session import get_session

_log = logging.getLogger("series_db")


def _next_sort_video(series_name: str, session) -> float:
    stmt = select(func.max(VideoSeriesItem.sort_order)).where(
        VideoSeriesItem.series_name == series_name)
    r = session.exec(stmt).first()
    return (r or 0) + 1.0


def _next_sort_image(series_name: str, session) -> float:
    stmt = select(func.max(ImageSeriesItem.sort_order)).where(
        ImageSeriesItem.series_name == series_name)
    r = session.exec(stmt).first()
    return (r or 0) + 1.0


# ═══════════════════════════════════════════════════════
# BIND
# ═══════════════════════════════════════════════════════

def add_video_to_series(series_name: str, video_id: str,
                        sort_order: Optional[float] = None) -> bool:
    """绑定视频到系列。"""
    with get_session("video") as session:
        if sort_order is None:
            sort_order = _next_sort_video(series_name, session)
        try:
            item = VideoSeriesItem(
                series_name=series_name, video_id=video_id,
                sort_order=sort_order)
            session.add(item)
            session.commit()
            return True
        except Exception:
            session.rollback()
            return False


def add_album_to_series(series_name: str, album_id: str,
                        sort_order: Optional[float] = None) -> bool:
    """绑定图集到系列。"""
    with get_session("image") as session:
        if sort_order is None:
            sort_order = _next_sort_image(series_name, session)
        try:
            item = ImageSeriesItem(
                series_name=series_name, album_id=album_id,
                sort_order=sort_order)
            session.add(item)
            session.commit()
            return True
        except Exception:
            session.rollback()
            return False


def add_batch_to_series(series_name: str,
                        items: list[tuple[str, str]]) -> int:
    """批量绑定。items: [(id, 'video'|'image'), ...]。"""
    if not items:
        return 0

    video_items = [(iid, series_name) for iid, t in items if t == "video"]
    album_items = [(iid, series_name) for iid, t in items if t == "image"]

    max_order = 0.0
    with get_session("video") as session:
        r = session.exec(
            select(func.max(VideoSeriesItem.sort_order))
            .where(VideoSeriesItem.series_name == series_name)
        ).first()
        if r is not None:
            max_order = max(max_order, r)
    with get_session("image") as session:
        r = session.exec(
            select(func.max(ImageSeriesItem.sort_order))
            .where(ImageSeriesItem.series_name == series_name)
        ).first()
        if r is not None:
            max_order = max(max_order, r)

    base = max_order
    ok = 0

    if video_items:
        with get_session("video") as session:
            for vid, sn in video_items:
                try:
                    base += 1
                    session.add(VideoSeriesItem(
                        series_name=sn, video_id=vid, sort_order=base))
                    session.flush()
                    ok += 1
                except Exception:
                    session.rollback()
                    base -= 1
            session.commit()

    if album_items:
        with get_session("image") as session:
            for aid, sn in album_items:
                try:
                    base += 1
                    session.add(ImageSeriesItem(
                        series_name=sn, album_id=aid, sort_order=base))
                    session.flush()
                    ok += 1
                except Exception:
                    session.rollback()
                    base -= 1
            session.commit()

    return ok


# ═══════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════

def get_series_items(series_name: str) -> list[dict]:
    """获取系列中所有项（视频+图集），按 sort_order 排序。"""
    result = []

    with get_session("video") as session:
        stmt = (
            select(VideoSeriesItem, Video)
            .join(Video, VideoSeriesItem.video_id == Video.id)
            .where(VideoSeriesItem.series_name == series_name)
            .order_by(VideoSeriesItem.sort_order, Video.id)
        )
        for si, v in session.exec(stmt).all():
            d = {
                "sort_order": si.sort_order,
                "id": v.id, "path": v.path,
                "file_size": v.file_size,
                "duration_min": v.duration_min,
                "thumb": v.thumb,
                "item_type": "video", "item_id": v.id,
                "filename": v.path.replace("\\", "/").split("/")[-1] if v.path else "",
            }
            result.append(d)

    with get_session("image") as session:
        stmt = (
            select(ImageSeriesItem, Album)
            .join(Album, ImageSeriesItem.album_id == Album.id)
            .where(ImageSeriesItem.series_name == series_name)
            .order_by(ImageSeriesItem.sort_order, Album.id)
        )
        for si, a in session.exec(stmt).all():
            d = {
                "sort_order": si.sort_order,
                "id": a.id, "name": a.name,
                "image_count": a.image_count,
                "file_size": a.file_size,
                "cover": a.cover,
                "item_type": "image", "item_id": a.id,
            }
            result.append(d)

    result.sort(key=lambda x: (x["sort_order"], x["item_id"]))
    return result


def list_all_series() -> list[dict]:
    """列出所有系列（跨 video + image）。"""
    groups: dict[str, dict] = {}

    with get_session("video") as session:
        stmt = (
            select(VideoSeriesItem.series_name,
                   func.count().label("cnt"))
            .group_by(VideoSeriesItem.series_name)
        )
        for name, cnt in session.exec(stmt).all():
            groups[name] = {"name": name, "video_count": cnt,
                            "image_count": 0, "total": cnt}

    with get_session("image") as session:
        stmt = (
            select(ImageSeriesItem.series_name,
                   func.count().label("cnt"))
            .group_by(ImageSeriesItem.series_name)
        )
        for name, cnt in session.exec(stmt).all():
            if name in groups:
                groups[name]["image_count"] = cnt
                groups[name]["total"] += cnt
            else:
                groups[name] = {"name": name, "video_count": 0,
                                "image_count": cnt, "total": cnt}

    return sorted(groups.values(), key=lambda g: (-g["total"], g["name"]))


def get_item_series(item_id: str, item_type: str = "video") -> list[str]:
    """查询某项所属的系列名列表。"""
    if item_type == "video":
        with get_session("video") as session:
            stmt = (
                select(VideoSeriesItem.series_name)
                .where(VideoSeriesItem.video_id == item_id)
                .order_by(VideoSeriesItem.series_name)
            )
            return list(session.exec(stmt).all())
    else:
        with get_session("image") as session:
            stmt = (
                select(ImageSeriesItem.series_name)
                .where(ImageSeriesItem.album_id == item_id)
                .order_by(ImageSeriesItem.series_name)
            )
            return list(session.exec(stmt).all())


def search_items(item_type: str, search: str = "",
                 page: int = 1, limit: int = 200) -> tuple[list[dict], int]:
    """搜索可用于绑定的视频或图集。"""
    if item_type == "video":
        with get_session("video") as session:
            stmt = select(Video)
            if search:
                stmt = stmt.where(Video.path.contains(search))
            total = session.exec(
                select(func.count()).select_from(stmt.subquery())
            ).one()
            offset = (page - 1) * limit
            rows = session.exec(
                stmt.order_by(Video.id.desc()).offset(offset).limit(limit)
            ).all()
            result = []
            for v in rows:
                fname = v.path.replace("\\", "/").split("/")[-1] if v.path else ""
                result.append({
                    "id": v.id, "path": v.path,
                    "duration_min": v.duration_min,
                    "file_size": v.file_size, "thumb": v.thumb,
                    "item_type": "video", "name": fname, "filename": fname,
                })
            return result, total
    else:
        with get_session("image") as session:
            stmt = select(Album)
            if search:
                stmt = stmt.where(Album.name.contains(search))
            total = session.exec(
                select(func.count()).select_from(stmt.subquery())
            ).one()
            offset = (page - 1) * limit
            rows = session.exec(
                stmt.order_by(Album.id.desc()).offset(offset).limit(limit)
            ).all()
            result = []
            for a in rows:
                result.append({
                    "id": a.id, "name": a.name,
                    "image_count": a.image_count,
                    "file_size": a.file_size, "cover": a.cover,
                    "item_type": "image",
                })
            return result, total


# ═══════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════

def update_sort(series_name: str, item_id: str, new_order: float,
                item_type: str = "video"):
    """更新某项的排序。"""
    if item_type == "video":
        with get_session("video") as session:
            stmt = (
                select(VideoSeriesItem)
                .where(VideoSeriesItem.series_name == series_name,
                       VideoSeriesItem.video_id == item_id)
            )
            item = session.exec(stmt).first()
            if item:
                item.sort_order = new_order
                session.add(item)
                session.commit()
    else:
        with get_session("image") as session:
            stmt = (
                select(ImageSeriesItem)
                .where(ImageSeriesItem.series_name == series_name,
                       ImageSeriesItem.album_id == item_id)
            )
            item = session.exec(stmt).first()
            if item:
                item.sort_order = new_order
                session.add(item)
                session.commit()


def reorder_series(series_name: str, ordered_items: list[tuple[str, str]]):
    """批量重排。ordered_items: [(item_id, item_type), ...]。"""
    for i, (item_id, item_type) in enumerate(ordered_items):
        update_sort(series_name, item_id, i + 1, item_type)


def rename_series(old_name: str, new_name: str) -> bool:
    """重命名系列（同时更新两个库）。"""
    with get_session("video") as session:
        items = session.exec(
            select(VideoSeriesItem).where(
                VideoSeriesItem.series_name == old_name)
        ).all()
        for item in items:
            item.series_name = new_name
            session.add(item)
        session.commit()

    with get_session("image") as session:
        items = session.exec(
            select(ImageSeriesItem).where(
                ImageSeriesItem.series_name == old_name)
        ).all()
        for item in items:
            item.series_name = new_name
            session.add(item)
        session.commit()
    return True


# ═══════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════

def remove_from_series(item_id: str, series_name: str,
                       item_type: str = "video"):
    """解绑单项。"""
    if item_type == "video":
        with get_session("video") as session:
            stmt = (
                select(VideoSeriesItem)
                .where(VideoSeriesItem.video_id == item_id,
                       VideoSeriesItem.series_name == series_name)
            )
            item = session.exec(stmt).first()
            if item:
                session.delete(item)
                session.commit()
    else:
        with get_session("image") as session:
            stmt = (
                select(ImageSeriesItem)
                .where(ImageSeriesItem.album_id == item_id,
                       ImageSeriesItem.series_name == series_name)
            )
            item = session.exec(stmt).first()
            if item:
                session.delete(item)
                session.commit()


def delete_series(series_name: str) -> int:
    """删除系列（从两个库）。返回移除的总项数。"""
    count = 0
    with get_session("video") as session:
        items = session.exec(
            select(VideoSeriesItem).where(
                VideoSeriesItem.series_name == series_name)
        ).all()
        count += len(items)
        for item in items:
            session.delete(item)
        session.commit()

    with get_session("image") as session:
        items = session.exec(
            select(ImageSeriesItem).where(
                ImageSeriesItem.series_name == series_name)
        ).all()
        count += len(items)
        for item in items:
            session.delete(item)
        session.commit()

    return count
