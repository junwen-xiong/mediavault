"""components/models.py — SQLModel 表定义测试。

运行方式: pytest tests/test_models.py -v

覆盖：
  双 MetaData 隔离（video_metadata / image_metadata）
  各模型字段默认值
  to_dict 序列化
  表名 / 主键 / 关联配置
"""

from components.models import (
    Album,
    AlbumTagLink,
    ImageFile,
    ImageSeries,
    ImageSeriesItem,
    ImageTag,
    Video,
    VideoSeries,
    VideoSeriesItem,
    VideoTag,
    VideoTagLink,
    image_metadata,
    video_metadata,
)

# ═══════════════════════════════════════════════════════════════
# 元数据隔离 — 两张独立 SQLite 的表归属不同 MetaData
# ═══════════════════════════════════════════════════════════════

def test_video_image_metadata_distinct():
    """video 和 image 使用两个独立 MetaData 实例。"""
    assert video_metadata is not image_metadata


def test_video_models_bound_to_video_metadata():
    """video.db 的全部模型绑定 video_metadata。"""
    for cls in (Video, VideoTag, VideoTagLink, VideoSeries, VideoSeriesItem):
        assert cls.metadata is video_metadata


def test_image_models_bound_to_image_metadata():
    """image.db 的全部模型绑定 image_metadata。"""
    for cls in (Album, ImageTag, AlbumTagLink, ImageFile, ImageSeries, ImageSeriesItem):
        assert cls.metadata is image_metadata


# ═══════════════════════════════════════════════════════════════
# 表名
# ═══════════════════════════════════════════════════════════════

def test_video_table_names():
    """video.db 各表物理表名符合约定。"""
    assert Video.__tablename__ == "videos"
    assert VideoTag.__tablename__ == "tag"
    assert VideoTagLink.__tablename__ == "video_tag"
    assert VideoSeries.__tablename__ == "series"
    assert VideoSeriesItem.__tablename__ == "series_item"


def test_image_table_names():
    """image.db 各表物理表名符合约定。"""
    assert Album.__tablename__ == "albums"
    assert ImageTag.__tablename__ == "tag"
    assert AlbumTagLink.__tablename__ == "album_tag"
    assert ImageFile.__tablename__ == "image_file"
    assert ImageSeries.__tablename__ == "series"
    assert ImageSeriesItem.__tablename__ == "series_item"


# ═══════════════════════════════════════════════════════════════
# 主键
# ═══════════════════════════════════════════════════════════════

def test_link_tables_composite_primary_key():
    """中间表使用复合主键（md5/fingerprint + tag_id）。"""
    assert set(VideoTagLink.__table__.primary_key.columns.keys()) == {"video_md5", "tag_id"}
    assert set(AlbumTagLink.__table__.primary_key.columns.keys()) == {"album_fingerprint", "tag_id"}


def test_video_id_is_text_primary_key():
    """videos.id 为 TEXT 主键（v{timestamp}{seq} 格式）。"""
    col = Video.__table__.columns["id"]
    assert col.primary_key
    assert str(col.type).lower() == "varchar"


# ═══════════════════════════════════════════════════════════════
# 字段默认值
# ═══════════════════════════════════════════════════════════════

def test_video_defaults():
    """Video 可选字段默认值：媒体技术字段全零/空，has_audio 默认 1。"""
    v = Video(id="v_mtest_default", md5="m" * 32, path=r"D:\media\video\a\t.mp4")
    assert v.file_size == 0
    assert v.duration_min == 0.0
    assert v.thumb == ""
    assert v.added_at == ""
    assert v.notes == ""
    assert v.favorite == 0
    assert v.vcodec == ""
    assert v.acodec == ""
    assert v.width == 0
    assert v.height == 0
    assert v.bitrate == 0
    assert v.has_audio == 1
    assert v.has_subtitle == 0
    assert v.rotate == 0
    assert v.video_stream_count == 1
    assert v.audio_stream_count == 1
    assert v.subtitle_stream_count == 0
    assert v.cache_path == ""
    assert v.hls_path == ""


def test_album_defaults():
    """Album 可选字段默认值：计数 0、封面为空。"""
    a = Album(id="a_mtest_default", name="图集", path=r"D:\media\image\a\x",
              fingerprint="f" * 32)
    assert a.image_count == 0
    assert a.file_size == 0
    assert a.cover == ""
    assert a.cover_image_id is None
    assert a.added_at == ""
    assert a.notes == ""
    assert a.favorite == 0


def test_image_file_defaults():
    """ImageFile 可选字段默认值：元数据零值、状态 0。"""
    img = ImageFile(album_id="a_mtest_img", filename="01.jpg")
    assert img.file_hash == ""
    assert img.file_size == 0
    assert img.width == 0
    assert img.height == 0
    assert img.orientation == 0
    assert img.format == ""
    assert img.thumb_path == ""
    assert img.thumb_status == 0
    assert img.image_status == 0
    assert img.sort_order == 0


def test_tag_defaults():
    """tag 表默认值：颜色/类型/图标/slug 有默认值。"""
    for cls in (VideoTag, ImageTag):
        t = cls(name="喜欢")
        assert t.color == "#636e72"
        assert t.tag_type == "user"
        assert t.icon == ""
        assert t.slug == ""
        assert t.id is None


def test_series_defaults():
    """series 表默认值：created_at 为空串。"""
    for cls in (VideoSeries, ImageSeries):
        s = cls(name="某系列")
        assert s.created_at == ""
        assert s.id is None


# ═══════════════════════════════════════════════════════════════
# to_dict 序列化
# ═══════════════════════════════════════════════════════════════

def test_video_to_dict_fields():
    """Video.to_dict 包含全部标量字段与 tags 列表。"""
    v = Video(id="v_mtest_td", md5="m" * 32, path=r"D:\media\video\a\t.mp4",
              quick_hash="q", file_size=1024, duration_min=2.5,
              vcodec="h264", width=1920, height=1080, rotate=90)
    d = v.to_dict()
    assert d["id"] == "v_mtest_td"
    assert d["md5"] == "m" * 32
    assert d["file_size"] == 1024
    assert d["duration_min"] == 2.5
    assert d["vcodec"] == "h264"
    assert d["width"] == 1920
    assert d["rotate"] == 90
    assert "cache_path" in d
    assert "hls_path" in d
    assert d["tags"] == []


def test_video_to_dict_without_tags():
    """Video.to_dict(with_tags=False) 不加载 tags，返回空列表。"""
    v = Video(id="v_mtest_td2", md5="m" * 32, path=r"D:\media\video\a\t.mp4")
    d = v.to_dict(with_tags=False)
    assert d["tags"] == []


def test_album_to_dict_fields():
    """Album.to_dict 包含 name/path/fingerprint/cover_image_id 与 tags。"""
    a = Album(id="a_mtest_td", name="海边写真", path=r"D:\media\image\a\x",
              fingerprint="f" * 32, image_count=3, cover_image_id=7)
    d = a.to_dict()
    assert d["name"] == "海边写真"
    assert d["fingerprint"] == "f" * 32
    assert d["image_count"] == 3
    assert d["cover_image_id"] == 7
    assert d["tags"] == []


# ═══════════════════════════════════════════════════════════════
# 唯一约束
# ═══════════════════════════════════════════════════════════════

def test_video_md5_unique():
    """videos.md5 带 UNIQUE 约束（去重键）。"""
    assert Video.__table__.columns["md5"].unique


def test_album_fingerprint_unique():
    """albums.fingerprint 带 UNIQUE 约束（去重键）。"""
    assert Album.__table__.columns["fingerprint"].unique
