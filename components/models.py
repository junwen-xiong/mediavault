"""
MediaVault SQLModel 表定义 — 单一真相源。

两个独立 SQLite 数据库: video.db + image.db。
通过两个 SQLModel 子类分别绑定独立的 MetaData:
  VideoModel → video_metadata → video.db
  ImageModel → image_metadata → image.db
"""

from typing import Optional
from sqlalchemy import MetaData
from sqlmodel import SQLModel, Field, Relationship

# ══════════════════════════════════════════════════════════════════
# 独立 MetaData
# ══════════════════════════════════════════════════════════════════

video_metadata = MetaData()
image_metadata = MetaData()


class VideoModel(SQLModel):
    """video.db 所有表的基类，绑定 video_metadata。"""
    metadata = video_metadata


class ImageModel(SQLModel):
    """image.db 所有表的基类，绑定 image_metadata。"""
    metadata = image_metadata


# ══════════════════════════════════════════════════════════════════
# video.db 模型
# ══════════════════════════════════════════════════════════════════

class VideoTag(VideoModel, table=True):
    """video.db 的标签表。"""
    __tablename__ = "tag"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=128, index=True, unique=True)
    slug: str = Field(default="", max_length=128)
    color: str = Field(default="#636e72", max_length=16)
    icon: str = Field(default="", max_length=64)
    created_at: str = Field(default="", max_length=32)
    tag_type: str = Field(default="user", max_length=16)
    # user=用户标签, technical=自动生成(编码/分辨率/特征)


class VideoTagLink(VideoModel, table=True):
    """视频-标签多对多中间表。"""
    __tablename__ = "video_tag"
    video_md5: str = Field(foreign_key="videos.md5", primary_key=True)
    tag_id: int = Field(foreign_key="tag.id", primary_key=True)


class Video(VideoModel, table=True):
    """视频表。"""
    __tablename__ = "videos"
    id: str = Field(primary_key=True)
    md5: str = Field(unique=True, index=True)
    quick_hash: str = Field(default="")
    path: str = Field(index=True)
    file_size: int = Field(default=0)
    duration_min: float = Field(default=0.0)
    thumb: str = Field(default="")
    added_at: str = Field(default="")
    notes: str = Field(default="")
    favorite: int = Field(default=0)
    vcodec: str = Field(default="")
    acodec: str = Field(default="")
    width: int = Field(default=0)         # 视频宽度(像素)
    height: int = Field(default=0)        # 视频高度(像素)
    bitrate: int = Field(default=0)       # 码率(bps)
    has_audio: int = Field(default=1)     # 0=无音频轨 1=有
    has_subtitle: int = Field(default=0)  # 0=无内嵌字幕 1=有
    rotate: int = Field(default=0)        # 旋转角度 0/90/180/270（手机拍摄常见）
    video_stream_count: int = Field(default=1)
    audio_stream_count: int = Field(default=1)
    subtitle_stream_count: int = Field(default=0)
    cache_path: str = Field(default="")      # HDD 转码缓存路径
    hls_path: str = Field(default="")        # HLS playlist 路径

    tags: list[VideoTag] = Relationship(
        link_model=VideoTagLink,
        sa_relationship_kwargs={"lazy": "selectin"},
    )

    def to_dict(self, with_tags: bool = True) -> dict:
        d = {
            "id": self.id, "md5": self.md5, "quick_hash": self.quick_hash,
            "path": self.path, "file_size": self.file_size,
            "duration_min": self.duration_min, "thumb": self.thumb,
            "added_at": self.added_at, "notes": self.notes,
            "favorite": self.favorite, "vcodec": self.vcodec,
            "acodec": self.acodec, "width": self.width, "height": self.height,
            "bitrate": self.bitrate, "has_audio": self.has_audio,
            "has_subtitle": self.has_subtitle, "rotate": self.rotate,
            "video_stream_count": self.video_stream_count,
            "audio_stream_count": self.audio_stream_count,
            "subtitle_stream_count": self.subtitle_stream_count,
            "cache_path": self.cache_path,
            "hls_path": self.hls_path,
        }
        if with_tags and self.tags is not None:
            d["tags"] = [t.name for t in self.tags]
        else:
            d["tags"] = []
        return d


class VideoSeries(VideoModel, table=True):
    """视频系列主表。"""
    __tablename__ = "series"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, index=True)
    created_at: str = Field(default="")


class VideoSeriesItem(VideoModel, table=True):
    """视频系列绑定。"""
    __tablename__ = "series_item"
    id: Optional[int] = Field(default=None, primary_key=True)
    series_id: int = Field(foreign_key="series.id", index=True)
    video_id: str = Field(foreign_key="videos.id")
    sort_order: float = Field(default=0.0)


# ══════════════════════════════════════════════════════════════════
# image.db 模型
# ══════════════════════════════════════════════════════════════════

class ImageTag(ImageModel, table=True):
    """image.db 的标签表。"""
    __tablename__ = "tag"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=128, index=True, unique=True)
    slug: str = Field(default="", max_length=128)
    color: str = Field(default="#636e72", max_length=16)
    icon: str = Field(default="", max_length=64)
    created_at: str = Field(default="", max_length=32)
    tag_type: str = Field(default="user", max_length=16)
    # user=用户标签, technical=自动生成


class AlbumTagLink(ImageModel, table=True):
    """图集-标签多对多中间表。"""
    __tablename__ = "album_tag"
    album_fingerprint: str = Field(foreign_key="albums.fingerprint", primary_key=True)
    tag_id: int = Field(foreign_key="tag.id", primary_key=True)


class Album(ImageModel, table=True):
    """图集表。"""
    __tablename__ = "albums"
    id: str = Field(primary_key=True)
    name: str = ""
    path: str = Field(index=True)
    fingerprint: str = Field(unique=True, index=True)
    image_count: int = Field(default=0)
    file_size: int = Field(default=0)
    cover: str = Field(default="")
    cover_image_id: Optional[int] = Field(default=None, index=True)  # → ImageFile.id
    added_at: str = Field(default="")
    notes: str = Field(default="")
    favorite: int = Field(default=0)

    images: list["ImageFile"] = Relationship(
        back_populates="album",
        sa_relationship_kwargs={"lazy": "selectin",
                                "foreign_keys": "[ImageFile.album_id]"},
    )
    tags: list[ImageTag] = Relationship(
        link_model=AlbumTagLink,
        sa_relationship_kwargs={"lazy": "selectin"},
    )

    def to_dict(self, with_tags: bool = True) -> dict:
        d = {
            "id": self.id, "name": self.name, "path": self.path,
            "fingerprint": self.fingerprint, "image_count": self.image_count,
            "file_size": self.file_size, "cover": self.cover,
            "cover_image_id": self.cover_image_id,
            "added_at": self.added_at, "notes": self.notes,
            "favorite": self.favorite,
        }
        if with_tags and self.tags is not None:
            d["tags"] = [t.name for t in self.tags]
        else:
            d["tags"] = []
        return d


class ImageFile(ImageModel, table=True):
    """单张图片明细 — 每张原图一条记录。"""
    __tablename__ = "image_file"
    id: Optional[int] = Field(default=None, primary_key=True)
    album_id: str = Field(foreign_key="albums.id", index=True)
    filename: str = ""
    file_hash: str = Field(default="", index=True)
    file_size: int = Field(default=0)
    width: int = Field(default=0)
    height: int = Field(default=0)
    orientation: int = Field(default=0)       # EXIF 方向 1-8
    format: str = Field(default="")           # jpg/png/webp...
    thumb_path: str = Field(default="")       # SSD WebP 缩略图路径
    thumb_status: int = Field(default=0)      # 0待生成 1成功 -1失败
    image_status: int = Field(default=0)      # 0正常 1缺失 2损坏
    sort_order: int = Field(default=0)

    album: Album = Relationship(
        back_populates="images",
        sa_relationship_kwargs={"foreign_keys": "[ImageFile.album_id]"},
    )


class ImageSeries(ImageModel, table=True):
    """图集系列主表。"""
    __tablename__ = "series"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, index=True)
    created_at: str = Field(default="")


class ImageSeriesItem(ImageModel, table=True):
    """图集系列绑定。"""
    __tablename__ = "series_item"
    id: Optional[int] = Field(default=None, primary_key=True)
    series_id: int = Field(foreign_key="series.id", index=True)
    album_id: str = Field(foreign_key="albums.id")
    sort_order: float = Field(default=0.0)
