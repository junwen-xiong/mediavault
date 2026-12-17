"""
数据库备份模块 — 将 SQLite 完整导出为 JSON，方便恢复（SQLModel 版）
"""

import json
import logging
import os

_log = logging.getLogger("backup")


def _data_dir() -> str:
    """返回 SSD 数据根目录（D:/ProgramData/MediaVault）。"""
    from components.library import DATA_DIR
    return DATA_DIR


def _json_path(lid: str, media_type: str) -> str:
    """返回库内 JSON 备份文件路径（{dbN}/{media_type}.json）。"""
    return os.path.join(_data_dir(), lid, f"{media_type}.json")


def _db_path(lid: str, media_type: str) -> str:
    """返回库内 SQLite 数据库文件路径（{dbN}/{media_type}.db）。"""
    return os.path.join(_data_dir(), lid, f"{media_type}.db")


# ══════════════════════════════════════════════════════════════
# 导出 DB → JSON
# ══════════════════════════════════════════════════════════════

def dump_tags(lid: str) -> None:
    """导出全局标签库到 tag.json。"""
    from sqlmodel import Session, select

    from components.database.session import get_engine
    from components.models import VideoTag

    fp = os.path.join(_data_dir(), lid, "tag.json")
    db = _db_path(lid, "video")
    if not os.path.exists(db):
        return

    engine = get_engine(db)
    with Session(engine) as session:
        tags = []
        for t in session.exec(select(VideoTag).order_by(VideoTag.id)).all():
            tags.append({
                "id": t.id, "name": t.name, "slug": t.slug,
                "color": t.color, "icon": t.icon,
            })

    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(tags, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    _log.info("tag.json 已导出: %d 个标签", len(tags))


def dump_video(lid: str) -> None:
    """导出视频库到 video.json。"""
    from sqlmodel import Session, select

    from components.database.session import get_engine
    from components.models import Video, VideoTag, VideoTagLink

    fp = _json_path(lid, "video")
    db = _db_path(lid, "video")
    if not os.path.exists(db):
        return

    engine = get_engine(db)
    with Session(engine) as session:
        videos = []
        for v in session.exec(select(Video).order_by(Video.id)).all():
            _ = v.tags if v.tags is not None else []
            tag_names = [t.name for t in (v.tags or [])]
            videos.append({
                "id": v.id, "md5": v.md5, "quick_hash": v.quick_hash,
                "path": v.path,
                "file_size": v.file_size, "duration_min": v.duration_min,
                "tags": tag_names, "thumb": v.thumb,
                "added_at": v.added_at, "notes": v.notes, "favorite": v.favorite,
                "vcodec": v.vcodec, "acodec": v.acodec,
                "width": v.width, "height": v.height,
                "bitrate": v.bitrate, "has_audio": v.has_audio,
                "has_subtitle": v.has_subtitle, "rotate": v.rotate,
                "video_stream_count": v.video_stream_count,
                "audio_stream_count": v.audio_stream_count,
                "subtitle_stream_count": v.subtitle_stream_count,
                "cache_path": v.cache_path, "hls_path": v.hls_path,
            })

        # 标签表 + 关联表（恢复时需要单独重建）
        tags = []
        for t in session.exec(select(VideoTag).order_by(VideoTag.id)).all():
            tags.append({
                "id": t.id, "name": t.name, "slug": t.slug,
                "color": t.color, "icon": t.icon,
                "created_at": t.created_at, "tag_type": t.tag_type,
            })
        video_tags = []
        for link in session.exec(select(VideoTagLink)).all():
            video_tags.append({
                "video_md5": link.video_md5, "tag_id": link.tag_id,
            })

    data = {"videos": videos, "tags": tags, "video_tags": video_tags}
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    _log.info("video.json 已导出: %d 条", len(videos))


def dump_image(lid: str) -> None:
    """导出图集库到 image.json。"""
    from sqlmodel import Session, select

    from components.database.session import get_engine
    from components.models import Album, AlbumTagLink, ImageFile, ImageTag

    fp = _json_path(lid, "image")
    db = _db_path(lid, "image")
    if not os.path.exists(db):
        return

    engine = get_engine(db)
    with Session(engine) as session:
        albums = []
        for a in session.exec(select(Album).order_by(Album.id)).all():
            _ = a.tags if a.tags is not None else []
            tag_names = [t.name for t in (a.tags or [])]
            albums.append({
                "id": a.id, "name": a.name, "path": a.path,
                "fingerprint": a.fingerprint,
                "image_count": a.image_count, "file_size": a.file_size,
                "cover": a.cover, "cover_image_id": a.cover_image_id,
                "tags": tag_names, "added_at": a.added_at,
                "notes": a.notes, "favorite": a.favorite,
            })

        image_files = []
        for img in session.exec(select(ImageFile).order_by(ImageFile.id)).all():
            image_files.append({
                "id": img.id, "album_id": img.album_id,
                "filename": img.filename, "file_hash": img.file_hash,
                "file_size": img.file_size, "width": img.width,
                "height": img.height, "orientation": img.orientation,
                "format": img.format, "thumb_path": img.thumb_path,
                "thumb_status": img.thumb_status,
                "image_status": img.image_status,
                "sort_order": img.sort_order,
            })

        # 标签表 + 关联表（恢复时需要单独重建）
        tags = []
        for t in session.exec(select(ImageTag).order_by(ImageTag.id)).all():
            tags.append({
                "id": t.id, "name": t.name, "slug": t.slug,
                "color": t.color, "icon": t.icon,
                "created_at": t.created_at, "tag_type": t.tag_type,
            })
        album_tags = []
        for link in session.exec(select(AlbumTagLink)).all():
            album_tags.append({
                "album_fingerprint": link.album_fingerprint, "tag_id": link.tag_id,
            })

    data = {"albums": albums, "image_files": image_files,
            "tags": tags, "album_tags": album_tags}
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, fp)
    _log.info("image.json 已导出: %d 条图集, %d 张图片", len(albums), len(image_files))


def dump_all(lid: str = "") -> None:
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
    """从 video.json 恢复视频库。"""
    from sqlmodel import Session, delete

    from components.database.session import get_engine
    from components.models import Video, VideoSeriesItem, VideoTag, VideoTagLink

    fp = _json_path(lid, "video")
    if not os.path.exists(fp):
        _log.warning("video.json 不存在: %s", fp)
        return 0

    with open(fp, encoding="utf-8") as f:
        data = json.load(f)

    engine = get_engine(_db_path(lid, "video"))
    with Session(engine) as session:
        # 清空旧数据（先删子表满足 FK：series_item → video_tag → videos → tag）
        session.exec(delete(VideoSeriesItem))
        session.exec(delete(VideoTagLink))
        session.exec(delete(Video))
        session.exec(delete(VideoTag))

        # 恢复标签表（保留原 id，供 video_tag 关联直接引用）
        for t in data.get("tags", []):
            session.add(VideoTag(
                id=t.get("id"),
                name=t["name"], slug=t.get("slug", ""),
                color=t.get("color", "#636e72"), icon=t.get("icon", ""),
                created_at=t.get("created_at", ""),
                tag_type=t.get("tag_type", "user")))

        session.commit()

        # 恢复视频（每条独立 savepoint，单条失败不影响其他）
        count = 0
        ok_md5s: set[str] = set()
        for v in data.get("videos", []):
            try:
                with session.begin_nested():
                    video = Video(
                        id=v["id"], md5=v["md5"],
                        quick_hash=v.get("quick_hash", ""),
                        path=v["path"],
                        file_size=v.get("file_size", 0),
                        duration_min=v.get("duration_min", 0.0),
                        thumb=v.get("thumb", ""), added_at=v.get("added_at", ""),
                        notes=v.get("notes", ""), favorite=v.get("favorite", 0),
                        vcodec=v.get("vcodec", ""), acodec=v.get("acodec", ""),
                        width=v.get("width", 0), height=v.get("height", 0),
                        bitrate=v.get("bitrate", 0), has_audio=v.get("has_audio", 1),
                        has_subtitle=v.get("has_subtitle", 0), rotate=v.get("rotate", 0),
                        video_stream_count=v.get("video_stream_count", 1),
                        audio_stream_count=v.get("audio_stream_count", 1),
                        subtitle_stream_count=v.get("subtitle_stream_count", 0),
                        cache_path=v.get("cache_path", ""),
                        hls_path=v.get("hls_path", ""),
                    )
                    session.add(video)
                    session.flush()
                    ok_md5s.add(v["md5"])
                    count += 1
            except Exception as e:
                _log.warning("恢复视频失败 %s: %s", v.get("id", "?"), e)

        # 恢复 video_tag 关联（video_md5 → tag_id 直接映射）
        link_count = 0
        for link in data.get("video_tags", []):
            md5 = link.get("video_md5", "")
            tid = link.get("tag_id")
            if md5 in ok_md5s and tid is not None:
                session.add(VideoTagLink(video_md5=md5, tag_id=tid))
                link_count += 1

        session.commit()
    _log.info("video.json 恢复完成: %d 条, %d 条标签关联", count, link_count)
    return count


def restore_image(lid: str) -> int:
    """从 image.json 恢复图集库（含 image_file）。"""
    from sqlmodel import Session, delete

    from components.database.session import get_engine
    from components.models import (
        Album,
        AlbumTagLink,
        ImageFile,
        ImageSeriesItem,
        ImageTag,
    )

    fp = _json_path(lid, "image")
    if not os.path.exists(fp):
        _log.warning("image.json 不存在: %s", fp)
        return 0

    with open(fp, encoding="utf-8") as f:
        data = json.load(f)

    engine = get_engine(_db_path(lid, "image"))
    with Session(engine) as session:
        # 清空旧数据（先删子表满足 FK：series_item → album_tag → image_file → albums → tag）
        session.exec(delete(ImageSeriesItem))
        session.exec(delete(AlbumTagLink))
        session.exec(delete(ImageFile))
        session.exec(delete(Album))
        session.exec(delete(ImageTag))

        # 恢复标签表（保留原 id，供 album_tag 关联直接引用）
        for t in data.get("tags", []):
            session.add(ImageTag(
                id=t.get("id"),
                name=t["name"], slug=t.get("slug", ""),
                color=t.get("color", "#636e72"), icon=t.get("icon", ""),
                created_at=t.get("created_at", ""),
                tag_type=t.get("tag_type", "user")))
        session.commit()

        # 恢复图集（每条独立 savepoint，单条失败不影响其他）
        count = 0
        ok_fps: set[str] = set()
        ok_ids: set[str] = set()
        for a in data.get("albums", []):
            try:
                with session.begin_nested():
                    album = Album(
                        id=a["id"], name=a["name"], path=a["path"],
                        fingerprint=a["fingerprint"],
                        image_count=a.get("image_count", 0),
                        file_size=a.get("file_size", 0),
                        cover=a.get("cover", ""),
                        cover_image_id=a.get("cover_image_id"),
                        added_at=a.get("added_at", ""),
                        notes=a.get("notes", ""), favorite=a.get("favorite", 0),
                    )
                    session.add(album)
                    session.flush()
                    ok_fps.add(a["fingerprint"])
                    ok_ids.add(a["id"])
                    count += 1
            except Exception as e:
                _log.warning("恢复图集失败 %s: %s", a.get("id", "?"), e)

        # 恢复 album_tag 关联（album_fingerprint → tag_id 直接映射）
        link_count = 0
        for link in data.get("album_tags", []):
            fp = link.get("album_fingerprint", "")
            tid = link.get("tag_id")
            if fp in ok_fps and tid is not None:
                session.add(AlbumTagLink(album_fingerprint=fp, tag_id=tid))
                link_count += 1

        # image_file 恢复（只恢复归属图集恢复成功的行，避免 FK 崩溃）
        img_count = 0
        for img in data.get("image_files", []):
            if img.get("album_id", "") not in ok_ids:
                continue
            try:
                session.add(ImageFile(
                    album_id=img["album_id"], filename=img.get("filename", ""),
                    file_hash=img.get("file_hash", ""),
                    file_size=img.get("file_size", 0),
                    width=img.get("width", 0), height=img.get("height", 0),
                    orientation=img.get("orientation", 0),
                    format=img.get("format", ""),
                    thumb_path=img.get("thumb_path", ""),
                    thumb_status=img.get("thumb_status", 0),
                    image_status=img.get("image_status", 0),
                    sort_order=img.get("sort_order", 0),
                ))
                img_count += 1
            except Exception as e:
                _log.warning("恢复图片失败 %s: %s", img.get("id", "?"), e)

        session.commit()
    _log.info("image.json 恢复完成: %d 条图集, %d 张图片, %d 条标签关联",
              count, img_count, link_count)
    return count


def restore_all(lid: str) -> dict:
    return {"video": restore_video(lid), "image": restore_image(lid)}
