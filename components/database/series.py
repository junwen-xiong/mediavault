"""
Series compatibility layer — delegates to video.py / image.py per-db APIs.

旧 API（name-based）→ 新 API（id-based）适配。
UI 重构后此文件可安全删除。
"""
import logging
from typing import Optional

from sqlmodel import select, func

from components.models import (
    VideoSeries, ImageSeries,
    VideoSeriesItem, ImageSeriesItem,
    Video, Album,
)
from components.database.session import get_session

_log = logging.getLogger("series_db")


# ═══════════════════════════════════════════════════════
# 内部辅助
# ═══════════════════════════════════════════════════════

def _video_sid_by_name(name: str) -> Optional[int]:
    with get_session("video") as session:
        s = session.exec(
            select(VideoSeries).where(VideoSeries.name == name)
        ).first()
        return s.id if s else None


def _image_sid_by_name(name: str) -> Optional[int]:
    with get_session("image") as session:
        s = session.exec(
            select(ImageSeries).where(ImageSeries.name == name)
        ).first()
        return s.id if s else None


# ═══════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════

def list_all_series() -> list[dict]:
    """列出所有系列（跨 video + image 合并）。"""
    groups: dict[str, dict] = {}

    with get_session("video") as session:
        stmt = (
            select(VideoSeries.name, func.count(VideoSeriesItem.id).label("cnt"))
            .join(VideoSeriesItem, VideoSeries.id == VideoSeriesItem.series_id, isouter=True)
            .group_by(VideoSeries.name)
        )
        for name, cnt in session.exec(stmt).all():
            groups[name] = {"name": name, "video_count": cnt,
                            "image_count": 0, "total": cnt}

    with get_session("image") as session:
        stmt = (
            select(ImageSeries.name, func.count(ImageSeriesItem.id).label("cnt"))
            .join(ImageSeriesItem, ImageSeries.id == ImageSeriesItem.series_id, isouter=True)
            .group_by(ImageSeries.name)
        )
        for name, cnt in session.exec(stmt).all():
            if name in groups:
                groups[name]["image_count"] = cnt
                groups[name]["total"] += cnt
            else:
                groups[name] = {"name": name, "video_count": 0,
                                "image_count": cnt, "total": cnt}

    return sorted(groups.values(), key=lambda g: (-g["total"], g["name"]))


def get_series_items(series_name: str) -> list[dict]:
    """获取系列中所有项（视频+图集），按 sort_order 排序。"""
    result = []

    # video
    vid_sid = _video_sid_by_name(series_name)
    if vid_sid is not None:
        with get_session("video") as session:
            stmt = (
                select(VideoSeriesItem, Video)
                .join(Video, VideoSeriesItem.video_id == Video.id)
                .where(VideoSeriesItem.series_id == vid_sid)
                .order_by(VideoSeriesItem.sort_order, Video.id)
            )
            for si, v in session.exec(stmt).all():
                result.append({
                    "sort_order": si.sort_order,
                    "id": v.id, "path": v.path,
                    "file_size": v.file_size,
                    "duration_min": v.duration_min,
                    "thumb": v.thumb,
                    "item_type": "video", "item_id": v.id,
                    "filename": v.path.replace("\\", "/").split("/")[-1] if v.path else "",
                })

    # image
    img_sid = _image_sid_by_name(series_name)
    if img_sid is not None:
        with get_session("image") as session:
            stmt = (
                select(ImageSeriesItem, Album)
                .join(Album, ImageSeriesItem.album_id == Album.id)
                .where(ImageSeriesItem.series_id == img_sid)
                .order_by(ImageSeriesItem.sort_order, Album.id)
            )
            for si, a in session.exec(stmt).all():
                result.append({
                    "sort_order": si.sort_order,
                    "id": a.id, "name": a.name,
                    "image_count": a.image_count,
                    "file_size": a.file_size,
                    "cover": a.cover,
                    "item_type": "image", "item_id": a.id,
                })

    result.sort(key=lambda x: (x["sort_order"], x["item_id"]))
    return result


def get_item_series(item_id: str, item_type: str = "video") -> list[str]:
    """查询某项所属的系列名列表。"""
    if item_type == "video":
        with get_session("video") as session:
            stmt = (
                select(VideoSeries.name)
                .join(VideoSeriesItem, VideoSeries.id == VideoSeriesItem.series_id)
                .where(VideoSeriesItem.video_id == item_id)
                .order_by(VideoSeries.name)
            )
            return list(session.exec(stmt).all())
    else:
        with get_session("image") as session:
            stmt = (
                select(ImageSeries.name)
                .join(ImageSeriesItem, ImageSeries.id == ImageSeriesItem.series_id)
                .where(ImageSeriesItem.album_id == item_id)
                .order_by(ImageSeries.name)
            )
            return list(session.exec(stmt).all())


def get_items_series_batch(item_ids: list[str], item_type: str = "video"
                           ) -> dict[str, list[str]]:
    """批量查询多项所属的系列名。一次 DB 往返，返回 {item_id: [series_names]}。"""
    if not item_ids:
        return {}
    if item_type == "video":
        with get_session("video") as session:
            stmt = (
                select(VideoSeriesItem.video_id, VideoSeries.name)
                .join(VideoSeries, VideoSeries.id == VideoSeriesItem.series_id)
                .where(VideoSeriesItem.video_id.in_(item_ids))
                .order_by(VideoSeries.name)
            )
            rows = session.exec(stmt).all()
    else:
        with get_session("image") as session:
            stmt = (
                select(ImageSeriesItem.album_id, ImageSeries.name)
                .join(ImageSeries, ImageSeries.id == ImageSeriesItem.series_id)
                .where(ImageSeriesItem.album_id.in_(item_ids))
                .order_by(ImageSeries.name)
            )
            rows = session.exec(stmt).all()
    result: dict[str, list[str]] = {iid: [] for iid in item_ids}
    for item_id, name in rows:
        result.setdefault(item_id, []).append(name)
    return result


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
# BIND
# ═══════════════════════════════════════════════════════

def add_video_to_series(series_name: str, video_id: str,
                        sort_order: Optional[float] = None) -> bool:
    """绑定视频到系列。自动创建系列。"""
    sid = _video_sid_by_name(series_name)
    if sid is None:
        from components.database.video import create_series
        sid = create_series(series_name)
    from components.database.video import add_to_series
    return add_to_series(sid, video_id, sort_order)


def add_album_to_series(series_name: str, album_id: str,
                        sort_order: Optional[float] = None) -> bool:
    """绑定图集到系列。自动创建系列。"""
    sid = _image_sid_by_name(series_name)
    if sid is None:
        from components.database.image import create_series
        sid = create_series(series_name)
    from components.database.image import add_to_series
    return add_to_series(sid, album_id, sort_order)


def add_batch_to_series(series_name: str,
                        items: list[tuple[str, str]]) -> int:
    """批量绑定。items: [(id, 'video'|'image'), ...]。"""
    if not items:
        return 0

    video_items = [(iid, series_name) for iid, t in items if t == "video"]
    album_items = [(iid, series_name) for iid, t in items if t == "image"]

    # ensure series exists
    vid_sid = _video_sid_by_name(series_name) if video_items else None
    img_sid = _image_sid_by_name(series_name) if album_items else None

    ok = 0

    if video_items:
        if vid_sid is None:
            from components.database.video import create_series, add_to_series
            vid_sid = create_series(series_name)
        else:
            from components.database.video import add_to_series
        for iid, _ in video_items:
            if add_to_series(vid_sid, iid):
                ok += 1

    if album_items:
        if img_sid is None:
            from components.database.image import create_series, add_to_series
            img_sid = create_series(series_name)
        else:
            from components.database.image import add_to_series
        for iid, _ in album_items:
            if add_to_series(img_sid, iid):
                ok += 1

    return ok


# ═══════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════

def update_sort(series_name: str, item_id: str, new_order: float,
                item_type: str = "video"):
    """更新某项的排序。"""
    if item_type == "video":
        sid = _video_sid_by_name(series_name)
        if sid is None:
            return
        with get_session("video") as session:
            si = session.exec(
                select(VideoSeriesItem).where(
                    VideoSeriesItem.series_id == sid,
                    VideoSeriesItem.video_id == item_id)
            ).first()
            if si:
                si.sort_order = new_order
                session.add(si)
                session.commit()
    else:
        sid = _image_sid_by_name(series_name)
        if sid is None:
            return
        with get_session("image") as session:
            si = session.exec(
                select(ImageSeriesItem).where(
                    ImageSeriesItem.series_id == sid,
                    ImageSeriesItem.album_id == item_id)
            ).first()
            if si:
                si.sort_order = new_order
                session.add(si)
                session.commit()


def reorder_series(series_name: str, ordered_items: list[tuple[str, str]]):
    """批量重排。ordered_items: [(item_id, item_type), ...]"""
    for i, (item_id, item_type) in enumerate(ordered_items):
        update_sort(series_name, item_id, i + 1, item_type)


def rename_series(old_name: str, new_name: str) -> bool:
    """重命名系列（同时更新两个库）。"""
    ok = False

    vid_sid = _video_sid_by_name(old_name)
    if vid_sid is not None:
        with get_session("video") as session:
            s = session.get(VideoSeries, vid_sid)
            if s:
                s.name = new_name
                session.add(s)
                session.commit()
                ok = True

    img_sid = _image_sid_by_name(old_name)
    if img_sid is not None:
        with get_session("image") as session:
            s = session.get(ImageSeries, img_sid)
            if s:
                s.name = new_name
                session.add(s)
                session.commit()
                ok = True

    return ok


# ═══════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════

def remove_from_series(item_id: str, series_name: str,
                       item_type: str = "video"):
    """解绑单项。"""
    if item_type == "video":
        sid = _video_sid_by_name(series_name)
        if sid is not None:
            from components.database.video import remove_from_series as rfs
            rfs(sid, item_id)
    else:
        sid = _image_sid_by_name(series_name)
        if sid is not None:
            from components.database.image import remove_from_series as rfs
            rfs(sid, item_id)


def delete_series(series_name: str) -> int:
    """删除系列（从两个库）。返回移除的总项数。"""
    count = 0
    from components.database.video import delete_series as vds
    vid_sid = _video_sid_by_name(series_name)
    if vid_sid is not None:
        count += vds(vid_sid)

    from components.database.image import delete_series as ids
    img_sid = _image_sid_by_name(series_name)
    if img_sid is not None:
        count += ids(img_sid)
    return count
