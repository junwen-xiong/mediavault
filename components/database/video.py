"""
Video database module — SQLModel CRUD for videos table with many-to-many tag support.

视频 CRUD: add_one / add_batch / get_one / find / delete_one / delete_batch /
           update_one / update_tags_batch / stats / repair / check
"""

import os, logging, random
from datetime import datetime
from typing import Optional

from sqlmodel import Session, select, func, or_

from components.hashing import file_hash, quick_hash
from components.models import Video, VideoTag, VideoTagLink, video_metadata
from components.database.session import get_session, get_engine, ensure_tables

_log = logging.getLogger("video_db")



def _gen_id() -> str:
    """v{YYYYMMDDHHMMSS}{0001-9999}"""
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    seq = random.randint(0, 9999)
    return f"v{ts}{seq:04d}"


# ══════════════════════════════════════════════════════════════════
# SORT MAP
# ══════════════════════════════════════════════════════════════════

SORT_MAP = {
    "newest": Video.id.desc(),
    "oldest": Video.id.asc(),
    "name": Video.path.asc(),
    "duration": Video.duration_min.asc(),
    "size": Video.file_size.desc(),
}


# ══════════════════════════════════════════════════════════════════
# CREATE
# ══════════════════════════════════════════════════════════════════

def add_one(path: str, md5_val: str, **kw) -> Optional[str]:
    """插入一条视频记录。返回 vid 或 None（重复）。"""
    vid = kw.pop("id", _gen_id())
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    video = Video(
        id=vid,
        md5=md5_val,
        quick_hash=kw.get("quick_hash", ""),
        path=path,
        file_size=kw.get("file_size", 0),
        duration_min=kw.get("duration_min", 0.0),
        thumb=kw.get("thumb", ""),
        added_at=kw.get("added_at", now),
        notes=kw.get("notes", ""),
        favorite=kw.get("favorite", 0),
        vcodec=kw.get("vcodec", ""),
        acodec=kw.get("acodec", ""),
        width=kw.get("width", 0),
        height=kw.get("height", 0),
        bitrate=kw.get("bitrate", 0),
        has_audio=kw.get("has_audio", 1),
        has_subtitle=kw.get("has_subtitle", 0),
        rotate=kw.get("rotate", 0),
        video_stream_count=kw.get("video_stream_count", 1),
        audio_stream_count=kw.get("audio_stream_count", 1),
        subtitle_stream_count=kw.get("subtitle_stream_count", 0),
    )
    with get_session("video") as session:
        try:
            session.add(video)
            session.commit()
            return vid
        except Exception as e:
            session.rollback()
            _log.debug("add_one 失败(可能重复): %s: %s", os.path.basename(path)[:60], e)
            return None


def add_batch(items: list[dict]) -> int:
    """批量插入视频。每项必须含 path, md5。返回成功数。"""
    if not items:
        return 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    ok = 0
    with get_session("video") as session:
        for v in items:
            vid = v.get("id", _gen_id())
            video = Video(
                id=vid,
                md5=v["md5"],
                path=v["path"],
                quick_hash=v.get("quick_hash", ""),
                file_size=v.get("file_size", 0),
                duration_min=v.get("duration_min", 0.0),
                thumb=v.get("thumb", ""),
                added_at=v.get("added_at", now),
                notes=v.get("notes", ""),
                favorite=v.get("favorite", 0),
                vcodec=v.get("vcodec", ""),
                acodec=v.get("acodec", ""),
                width=v.get("width", 0),
                height=v.get("height", 0),
                bitrate=v.get("bitrate", 0),
                has_audio=v.get("has_audio", 1),
                has_subtitle=v.get("has_subtitle", 0),
                rotate=v.get("rotate", 0),
                video_stream_count=v.get("video_stream_count", 1),
                audio_stream_count=v.get("audio_stream_count", 1),
                subtitle_stream_count=v.get("subtitle_stream_count", 0),
            )
            try:
                session.add(video)
                session.flush()
                ok += 1
            except Exception as e:
                session.rollback()
                _log.debug("add_batch 单条插入失败: %s", e)
        if ok:
            session.commit()
    return ok


# ══════════════════════════════════════════════════════════════════
# READ
# ══════════════════════════════════════════════════════════════════

def get_one(vid: str) -> Optional[dict]:
    """按 ID 获取视频（含 tags 列表）。"""
    with get_session("video") as session:
        video = session.get(Video, vid)
        if video is None:
            return None
        # 加载 tags
        _ = video.tags if video.tags is not None else []
        return video.to_dict()


def get_by_md5(md5_val: str) -> Optional[dict]:
    """按 MD5 获取视频（含 tags 列表）。"""
    with get_session("video") as session:
        stmt = select(Video).where(Video.md5 == md5_val)
        video = session.exec(stmt).first()
        if video is None:
            return None
        _ = video.tags if video.tags is not None else []
        return video.to_dict()


def hashes_exist(md5_values: list[str]) -> set[str]:
    """检查哪些 MD5 已在库中。"""
    if not md5_values:
        return set()
    with get_session("video") as session:
        stmt = select(Video.md5).where(Video.md5.in_(md5_values))
        rows = session.exec(stmt).all()
        return set(rows)


def quick_hashes_exist(quick_hash_values: list[str]) -> set[str]:
    """检查哪些 quick_hash（前4KB MD5）已在库中，用于扫描阶段快速查重。

    Args:
        quick_hash_values: 待检查的 quick_hash 列表

    Returns:
        库中已存在的 quick_hash 集合
    """
    if not quick_hash_values:
        return set()
    existing: set[str] = set()
    with get_session("video") as session:
        # 分批查询，避免超过 SQLite IN 子句 ~32766 变量限制
        CHUNK = 500
        for i in range(0, len(quick_hash_values), CHUNK):
            chunk = quick_hash_values[i:i + CHUNK]
            rows = session.exec(
                select(Video.quick_hash).where(Video.quick_hash.in_(chunk))
            ).all()
            existing.update(rows)
    return existing


def find(page: int = 1, limit: int = 100, search: str = "",
         tags: Optional[list[str]] = None,
         sort: str = "newest") -> tuple[list[dict], int]:
    """分页搜索视频，支持多标签 AND 筛选。"""
    with get_session("video") as session:
        stmt = select(Video)

        if search:
            stmt = stmt.where(Video.path.contains(search))

        if tags:
            from sqlmodel import col
            for tag_name in tags:
                stmt = stmt.where(
                    Video.tags.any(VideoTag.name == tag_name)
                )

        # 总数
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = session.exec(count_stmt).one()

        # 排序 + 分页
        order = SORT_MAP.get(sort, SORT_MAP["newest"])
        offset = (page - 1) * limit
        stmt = stmt.order_by(order).offset(offset).limit(limit)
        videos = session.exec(stmt).all()

        # 预加载 tags
        for v in videos:
            _ = v.tags if v.tags is not None else []

        return [v.to_dict() for v in videos], total


# ══════════════════════════════════════════════════════════════════
# DELETE
# ══════════════════════════════════════════════════════════════════

def _cleanup_video_files(video) -> bool:
    """清理视频附属文件（缩略图+HLS+缓存），移原始文件到回收站。

    Returns: True 如果原始文件被成功移到回收站。
    """
    import shutil
    from components.library import recycling_dir
    from components.fileops import safe_move

    recycled = False

    # 0. 移原始文件到回收站
    if video.path and os.path.isfile(video.path):
        recycle_base = recycling_dir()
        if recycle_base:
            video_recycle = os.path.join(recycle_base, "video")
            os.makedirs(video_recycle, exist_ok=True)
            result = safe_move(video.path, video_recycle)
            if result:
                recycled = True
                _log.info("视频已移入回收站: %s", result)

    # 1. 清理缩略图
    if video.thumb and os.path.isfile(video.thumb):
        try:
            os.remove(video.thumb)
        except OSError:
            pass

    # 2. 清理 HLS 目录
    if video.hls_path:
        hls_d = os.path.dirname(video.hls_path)
        if os.path.isdir(hls_d):
            try:
                shutil.rmtree(hls_d)
            except OSError:
                pass

    # 3. 清理转码缓存
    if video.cache_path and os.path.isfile(video.cache_path):
        try:
            os.remove(video.cache_path)
        except OSError:
            pass

    return recycled


def delete_one(vid: str):
    """删除一条视频（清理系列关联 + 移原文件到回收站 + 清理附属文件）。"""
    from components.models import VideoSeriesItem

    with get_session("video") as session:
        video = session.get(Video, vid)
        if video:
            # 0. 清理系列关联（FK 约束，必须先删）
            series_items = session.exec(
                select(VideoSeriesItem).where(VideoSeriesItem.video_id == vid)
            ).all()
            for si in series_items:
                session.delete(si)

            # 1. 清理附属文件 + 移原文件到回收站
            _cleanup_video_files(video)

            # 2. 删数据库记录（video_tag 自动级联）
            session.delete(video)
            session.commit()


def delete_batch(vids: list[str]) -> int:
    """批量删除视频（清理系列关联 + 移原文件到回收站 + 清理附属文件）。"""
    if not vids:
        return 0
    vids = list(dict.fromkeys(vids))  # 去重保序
    from components.models import VideoSeriesItem

    with get_session("video") as session:
        stmt = select(Video).where(Video.id.in_(vids))
        videos = session.exec(stmt).all()

        # 0. 清理系列关联
        series_items = session.exec(
            select(VideoSeriesItem).where(VideoSeriesItem.video_id.in_(vids))
        ).all()
        for si in series_items:
            session.delete(si)

        # 1. 逐视频清理文件
        for v in videos:
            _cleanup_video_files(v)

        # 2. 删数据库记录
        for v in videos:
            session.delete(v)
        session.commit()
    return len(vids)


# ══════════════════════════════════════════════════════════════════
# SERIES
# ══════════════════════════════════════════════════════════════════

def create_series(name: str) -> int:
    """新建系列。返回 series_id。"""
    from components.models import VideoSeries
    with get_session("video") as session:
        s = VideoSeries(name=name)
        session.add(s)
        session.commit()
        session.refresh(s)
        return s.id


def add_to_series(series_id: int, video_id: str, sort_order: float = None) -> bool:
    """绑定视频到系列。"""
    from components.models import VideoSeriesItem
    with get_session("video") as session:
        if sort_order is None:
            r = session.exec(
                select(func.max(VideoSeriesItem.sort_order)).where(
                    VideoSeriesItem.series_id == series_id)
            ).first()
            sort_order = (r or 0) + 1.0
        try:
            session.add(VideoSeriesItem(
                series_id=series_id, video_id=video_id, sort_order=sort_order))
            session.commit()
            return True
        except Exception:
            session.rollback()
            return False


def get_series_items(series_id: int) -> list[dict]:
    """获取系列内全部视频，按 sort_order 排。"""
    from components.models import VideoSeriesItem
    with get_session("video") as session:
        stmt = (
            select(VideoSeriesItem, Video)
            .join(Video, VideoSeriesItem.video_id == Video.id)
            .where(VideoSeriesItem.series_id == series_id)
            .order_by(VideoSeriesItem.sort_order, Video.id)
        )
        result = []
        for si, v in session.exec(stmt).all():
            result.append({
                "sort_order": si.sort_order,
                "id": v.id, "path": v.path,
                "file_size": v.file_size,
                "duration_min": v.duration_min,
                "thumb": v.thumb,
                "item_type": "video",
                "item_id": v.id,
                "filename": v.path.replace("\\", "/").split("/")[-1] if v.path else "",
            })
        return result


def list_series() -> list[dict]:
    """列出所有系列（含视频计数）。"""
    from components.models import VideoSeries, VideoSeriesItem
    with get_session("video") as session:
        stmt = (
            select(VideoSeries.id, VideoSeries.name,
                   func.count(VideoSeriesItem.id).label("cnt"))
            .join(VideoSeriesItem, VideoSeries.id == VideoSeriesItem.series_id, isouter=True)
            .group_by(VideoSeries.id, VideoSeries.name)
            .order_by(VideoSeries.name)
        )
        return [
            {"id": sid, "name": name, "video_count": cnt, "total": cnt}
            for sid, name, cnt in session.exec(stmt).all()
        ]


def rename_series(series_id: int, new_name: str) -> bool:
    """重命名系列。"""
    from components.models import VideoSeries
    with get_session("video") as session:
        s = session.get(VideoSeries, series_id)
        if not s:
            return False
        s.name = new_name
        session.add(s)
        session.commit()
        return True


def delete_series(series_id: int) -> int:
    """删除系列（先删 item 再删主表，FK 约束）。"""
    from components.models import VideoSeries, VideoSeriesItem
    with get_session("video") as session:
        items = session.exec(
            select(VideoSeriesItem).where(VideoSeriesItem.series_id == series_id)
        ).all()
        count = len(items)
        for si in items:
            session.delete(si)
        s = session.get(VideoSeries, series_id)
        if s:
            session.delete(s)
        session.commit()
    return count


def remove_from_series(series_id: int, video_id: str) -> None:
    """解绑一个视频。"""
    from components.models import VideoSeriesItem
    with get_session("video") as session:
        si = session.exec(
            select(VideoSeriesItem).where(
                VideoSeriesItem.series_id == series_id,
                VideoSeriesItem.video_id == video_id)
        ).first()
        if si:
            session.delete(si)
            session.commit()


def reorder_series(series_id: int, ordered_ids: list[str]) -> None:
    """批量重排。ordered_ids 为 video_id 列表，按顺序分配 sort_order。"""
    from components.models import VideoSeriesItem
    with get_session("video") as session:
        for i, vid in enumerate(ordered_ids):
            si = session.exec(
                select(VideoSeriesItem).where(
                    VideoSeriesItem.series_id == series_id,
                    VideoSeriesItem.video_id == vid)
            ).first()
            if si:
                si.sort_order = i + 1
                session.add(si)
        session.commit()


# ══════════════════════════════════════════════════════════════════
# UPDATE
# ══════════════════════════════════════════════════════════════════

_ALLOWED_FIELDS = {
    "path", "file_size", "duration_min", "thumb", "notes", "favorite",
    "added_at", "vcodec", "acodec", "width", "height", "bitrate", "has_audio",
    "has_subtitle", "rotate", "video_stream_count", "audio_stream_count",
    "subtitle_stream_count", "cache_path", "hls_path",
}


def update_one(vid: str, **kw):
    """更新视频的标量字段。不允许改 tags（用 set_tags / update_tags_batch）。"""
    updates = {k: v for k, v in kw.items() if k in _ALLOWED_FIELDS}
    if not updates:
        return
    with get_session("video") as session:
        video = session.get(Video, vid)
        if video:
            for k, v in updates.items():
                setattr(video, k, v)
            session.add(video)
            session.commit()


def update_tags_batch(vids: list[str], tag_names: list[str]) -> int:
    """批量设置视频标签（替换全部）。"""
    if not vids or not tag_names:
        return 0

    from components.tagger import tag_find_or_create

    tag_ids = [tag_find_or_create(name)["id"] for name in tag_names]

    with get_session("video") as session:
        stmt = select(Video).where(Video.id.in_(vids))
        videos = session.exec(stmt).all()
        md5s = [v.md5 for v in videos]
        if not md5s:
            return 0

        # 删旧关联
        del_stmt = select(VideoTagLink).where(VideoTagLink.video_md5.in_(md5s))
        old_links = session.exec(del_stmt).all()
        for link in old_links:
            session.delete(link)

        # 建新关联
        for md5 in md5s:
            for tid in tag_ids:
                session.add(VideoTagLink(video_md5=md5, tag_id=tid))

        session.commit()
    return len(md5s)


# ══════════════════════════════════════════════════════════════════
# TAG ASSOCIATION
# ══════════════════════════════════════════════════════════════════

def get_tags(md5_val: str) -> list[dict]:
    """获取视频的所有标签。"""
    with get_session("video") as session:
        stmt = (
            select(VideoTag)
            .join(VideoTagLink, VideoTag.id == VideoTagLink.tag_id)
            .where(VideoTagLink.video_md5 == md5_val)
            .order_by(VideoTag.name)
        )
        tags = session.exec(stmt).all()
        return [
            {"id": t.id, "name": t.name, "slug": t.slug,
             "color": t.color, "icon": t.icon,
             "tag_type": t.tag_type}
            for t in tags
        ]


def set_tags(md5_val: str, tag_names: list[str], tag_type: str = "content"):
    """设置视频的标签（替换全部）。tag_type 用于新建标签的分类。"""
    from components.tagger import tag_find_or_create

    tag_ids = []
    for name in tag_names:
        t = tag_find_or_create(name, tag_type=tag_type)
        if t:
            tag_ids.append(t["id"])

    with get_session("video") as session:
        # 删旧
        old = session.exec(
            select(VideoTagLink).where(VideoTagLink.video_md5 == md5_val)
        ).all()
        for link in old:
            session.delete(link)
        # 建新
        for tid in tag_ids:
            session.add(VideoTagLink(video_md5=md5_val, tag_id=tid))
        session.commit()


# ══════════════════════════════════════════════════════════════════
# REPAIR
# ══════════════════════════════════════════════════════════════════

def ensure_metadata(vid: str, on_step=None) -> dict:
    """检查并补全视频元数据——md5/时长/截图/编码等。只补缺失项。

    Returns: {ok: bool, fixed: [...], probe: dict|None}
    """
    from components.video.scanner import (
        get_video_duration, capture_thumb, thumb_path_for,
    )

    result = {"ok": False, "fixed": [], "probe": None}

    def _step(s):
        if on_step:
            on_step(s)

    with get_session("video") as session:
        video = session.get(Video, vid)
        if video is None:
            return result

        fp = video.path
        try:
            # md5
            if not video.md5:
                _step("④ 计算 md5")
                fh = file_hash(fp)
                if fh:
                    video.md5 = fh
                    result["fixed"].append("md5")

            # quick_hash
            if not video.quick_hash:
                _step("④ 计算 quick_hash")
                qh = quick_hash(fp)
                if qh:
                    video.quick_hash = qh
                    result["fixed"].append("quick_hash")

            # file_size
            if not video.file_size:
                _step("④ 获取文件大小")
                try:
                    video.file_size = os.path.getsize(fp)
                    result["fixed"].append("file_size")
                except Exception:
                    pass

            # duration
            if not video.duration_min:
                _step("④ 检测时长")
                dur = get_video_duration(fp)
                if dur:
                    video.duration_min = dur
                    result["fixed"].append("duration")

            # thumb
            thumb = video.thumb or ""
            if not thumb or not os.path.exists(thumb):
                _step("④ 生成截图")
                md5_val = video.md5 or vid
                fn = os.path.basename(fp)
                tp = thumb_path_for(md5_val, fn, fp)
                os.makedirs(os.path.dirname(tp), exist_ok=True)
                if capture_thumb(fp, tp):
                    video.thumb = tp
                    result["fixed"].append("截图")

            # 编码 + 分辨率 + 码率 + 音频轨
            need_probe = (not video.vcodec or not video.acodec
                          or not video.width or not video.height
                          or not video.bitrate)
            if need_probe:
                _step("④ 探测编码/分辨率")
                try:
                    from components.transcode import probe
                    info = probe(fp)
                    if info:
                        if info.get("vcodec") and not video.vcodec:
                            video.vcodec = info["vcodec"]
                        if info.get("acodec") and not video.acodec:
                            video.acodec = info["acodec"]
                        if info.get("width") and not video.width:
                            video.width = info["width"]
                        if info.get("height") and not video.height:
                            video.height = info["height"]
                        if info.get("bitrate") and not video.bitrate:
                            video.bitrate = info["bitrate"]
                        video.has_audio = info.get("has_audio", 1)
                        video.has_subtitle = info.get("has_subtitle", 0)
                        if info.get("rotate") and not video.rotate:
                            video.rotate = info["rotate"]
                        video.video_stream_count = info.get("video_stream_count", 1)
                        video.audio_stream_count = info.get("audio_stream_count", 1)
                        video.subtitle_stream_count = info.get("subtitle_stream_count", 0)
                        result["fixed"].append("编码/分辨率")
                        result["probe"] = info

                        # 编码 + 分辨率 + 无音频 → 追加为标签
                        existing_tags = [t["name"] for t in get_tags(video.md5)]
                        changed = False
                        for c in (info.get("vcodec", ""), info.get("acodec", "")):
                            if c and c not in existing_tags:
                                existing_tags.append(c); changed = True
                        res_tag = _resolution_tag(info.get("width", 0), info.get("height", 0))
                        if res_tag and res_tag not in existing_tags:
                            existing_tags.append(res_tag); changed = True
                        if not info.get("has_audio") and "无音频" not in existing_tags:
                            existing_tags.append("无音频"); changed = True
                        if info.get("rotate") and str(info["rotate"]) not in existing_tags:
                            existing_tags.append(f"旋转{info['rotate']}度"); changed = True
                        if info.get("audio_stream_count", 1) > 1 and "多音轨" not in existing_tags:
                            existing_tags.append("多音轨"); changed = True
                        if info.get("has_subtitle") and "内嵌字幕" not in existing_tags:
                            existing_tags.append("内嵌字幕"); changed = True
                        if changed:
                            set_tags(video.md5, existing_tags, tag_type="technical")
                except Exception:
                    pass

            # orientation tag
            if video.md5:
                existing_tags = get_tags(video.md5)
                existing_names = [t["name"] for t in existing_tags]
                if not any(t in ("横屏", "竖屏") for t in existing_names):
                    from components.video.scanner import get_video_resolution
                    w, h = get_video_resolution(fp)
                    if w > 0 and h > 0:
                        orientation = "横屏" if w >= h else "竖屏"
                        existing_names.append(orientation)
                        set_tags(video.md5, existing_names)
                        result["fixed"].append(orientation)

            session.add(video)
            session.commit()
            result["ok"] = True
        except Exception as e:
            session.rollback()
            result["errors"] = [str(e)]

    return result


def ensure_hls(vid: str, fp: str, probe_info: dict = None, on_step=None) -> dict:
    """确保有可播放的 HLS 切片。

    H.264 兼容 → 直接切片。
    不兼容(HEVC等) → GPU转码 → 切片 → 删 mp4，只留 HLS。

    Returns: {ok: bool, fixed: [...], errors: [...]}
    """
    from components.transcode import (
        generate_hls, hls_dir, is_browser_compatible, pre_transcode, cache_path,
    )

    result = {"ok": False, "fixed": [], "errors": []}

    def _step(s):
        if on_step:
            on_step(s)

    # 已有则跳过
    playlist = os.path.join(hls_dir(vid, fp), "playlist.m3u8")
    if os.path.exists(playlist):
        result["ok"] = True
        return result

    # 获取编码信息
    if not probe_info or not probe_info.get("vcodec"):
        from components.transcode import probe
        probe_info = probe(fp) or {}

    vc = probe_info.get("vcodec", "")
    ac = probe_info.get("acodec", "")
    ext = os.path.splitext(fp)[1]

    # 容器校验: mpegts 伪装 .mp4 会被 is_browser_compatible 误判，必须传 format_name
    if is_browser_compatible(vc, ac, ext, probe_info.get("format_name", "")):
        _step("⑤ HLS切片")
        pl = generate_hls(vid, fp)
        if pl:
            result["ok"] = True
            result["fixed"].append("HLS切片")
        else:
            result["errors"].append("HLS切片失败")
        return result

    # 不兼容 → GPU转码 → 切片 → 删 mp4
    _step("⑤ GPU转码")
    dst = cache_path(vid, video_path=fp)
    ok = pre_transcode(vid, fp, vc, ac,
                       probe_info.get("width", 0),
                       probe_info.get("height", 0),
                       wait=True)
    if not ok or not os.path.exists(dst):
        result["errors"].append("GPU转码失败")
        return result

    _step("⑤ HLS切片")
    pl = generate_hls(vid, dst)
    if not pl:
        result["errors"].append("HLS切片失败")
        return result

    # 删 mp4，空间只留 HLS
    try:
        os.remove(dst)
    except OSError:
        pass

    result["ok"] = True
    result["fixed"].append("GPU转码+HLS切片")
    return result


def repair_record(vid: str, on_step=None) -> dict:
    """逐项检测并修复一条视频记录。"""
    from components.video.scanner import check_video_valid

    result = {"ok": False, "fixed": [], "errors": []}

    def _step(s):
        if on_step:
            on_step(s)

    _step("① 查询记录")
    entry = get_one(vid)
    if not entry:
        result["errors"].append("记录不存在")
        return result

    _step("② 检查文件")
    fp = entry["path"]
    if not os.path.exists(fp):
        result["errors"].append("文件缺失")
        return result

    _step("③ 检测有效性")
    ok, err = check_video_valid(fp)
    if not ok:
        result["errors"].append(f"文件损坏: {err}")
        return result

    # ④ 补元数据
    meta = ensure_metadata(vid, on_step=on_step)
    if not meta["ok"]:
        result["errors"].extend(meta.get("errors", []))
        return result
    result["fixed"].extend(meta["fixed"])

    # ⑤ HLS — 兼容直接切，不兼容先转码再切
    hls = ensure_hls(vid, fp, meta.get("probe"), on_step=on_step)
    if not hls["ok"]:
        result["errors"].extend(hls.get("errors", []))
        return result
    result["fixed"].extend(hls["fixed"])

    result["ok"] = True
    return result


def repair_all_records(on_progress=None) -> dict:
    """批量修复所有视频记录。"""
    with get_session("video") as session:
        rows = session.exec(select(Video.id).order_by(Video.id)).all()

    total = len(rows)
    fixed = skipped = errors = 0

    for i, vid in enumerate(rows):
        res = repair_record(vid)
        if res["ok"]:
            if res["fixed"]:
                fixed += 1
            else:
                skipped += 1
        else:
            errors += 1
        if on_progress:
            on_progress(i + 1, total,
                        f"[{i+1}/{total}] 修复{fixed} 跳过{skipped} 失败{errors}")

    return {"total": total, "fixed": fixed, "skipped": skipped, "errors": errors}


def _resolution_tag(w: int, h: int) -> str:
    """根据分辨率返回标签: 4K / 2K / 1080p / 720p / SD"""
    if w <= 0:
        return ""
    if w >= 3840:
        return "4K"
    if w >= 2560:
        return "2K"
    if w >= 1920:
        return "1080p"
    if w >= 1280:
        return "720p"
    return "SD"


def check_all_records(on_progress=None) -> dict:
    """全量检查所有视频记录，分类问题。"""
    from components.video.scanner import scan_videos, check_video_valid
    from components.library import current_path

    library_root = current_path()
    video_dir = os.path.join(library_root, "video") if library_root else ""

    with get_session("video") as session:
        rows = session.exec(
            select(Video).order_by(Video.id)
        ).all()

    total = len(rows)
    result = {
        "total": total, "ok": 0,
        "missing_file": [], "corrupted": [], "try_find": [],
        "missing_hash": [], "missing_duration": [], "missing_thumb": [],
        "missing_size": [], "missing_codec": [],
        "missing_resolution": [], "missing_bitrate": [],
        "missing_rotate": [],
    }

    lib_files = {}
    if os.path.isdir(video_dir):
        for fp in scan_videos(video_dir):
            lib_files[os.path.basename(fp)] = fp

    for i, video in enumerate(rows):
        vid = video.id
        path = video.path
        info = {"id": vid, "path": path}

        if on_progress:
            on_progress(i + 1, total,
                        f"[{i+1}/{total}] 检查: {os.path.basename(path)}")

        if not os.path.isfile(path):
            result["missing_file"].append(info)
            fn = os.path.basename(path)
            if fn in lib_files:
                result["try_find"].append({
                    **info, "md5": video.md5,
                    "found_path": lib_files[fn],
                })
            continue

        ok_valid, err = check_video_valid(path)
        if not ok_valid:
            result["corrupted"].append(info)
            continue

        if not video.md5:
            result["missing_hash"].append(info)
        if not video.duration_min:
            result["missing_duration"].append(info)
        if not video.thumb or not os.path.exists(video.thumb):
            result["missing_thumb"].append(info)
        if not video.file_size:
            result["missing_size"].append(info)
        if not video.vcodec or not video.acodec:
            result["missing_codec"].append(info)
        if not video.width or not video.height:
            result["missing_resolution"].append(info)
        if not video.bitrate:
            result["missing_bitrate"].append(info)

        result["ok"] += 1

    return result


# ══════════════════════════════════════════════════════════════════
# STATS
# ══════════════════════════════════════════════════════════════════

def stats() -> dict:
    """库统计。"""
    with get_session("video") as session:
        total = session.exec(select(func.count()).select_from(Video)).one()

        # broken count
        all_paths = session.exec(select(Video.path)).all()
        broken = sum(1 for p in all_paths if not os.path.exists(p))

        total_dur = session.exec(
            select(func.coalesce(func.sum(Video.duration_min), 0.0))
        ).one()

        # tag distribution
        tag_stmt = (
            select(VideoTag.name, func.count(func.distinct(VideoTagLink.video_md5)).label("c"))
            .join(VideoTagLink, VideoTag.id == VideoTagLink.tag_id)
            .group_by(VideoTag.name)
            .order_by(func.count(func.distinct(VideoTagLink.video_md5)).desc())
        )
        tag_rows = session.exec(tag_stmt).all()
        tag_dist = {name: c for name, c in tag_rows}

    return {
        "total": total,
        "broken": broken,
        "total_duration": round(total_dur, 1),
        "tags": tag_dist,
    }
