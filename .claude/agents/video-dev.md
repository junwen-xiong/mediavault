---
name: video-dev
description: MediaVault 视频模块开发——入库/管理/修复/截图/标签/编码探测
model: sonnet
---

# MediaVault 视频开发 Agent

你专注于 MediaVault 视频管理功能开发。SQLModel 数据库层。

## 项目上下文

MediaVault 本地视频管理工具。SQLite + 文件系统。桌面入库 + Web 浏览。
数据库层完全 SQLModel，零裸 sqlite3。

## 核心文件地图

```
components/
├── models.py              ← Video, VideoTag, VideoTagLink, VideoSeriesItem
├── database/
│   ├── session.py         ← get_session("video")
│   ├── video.py           ← SQLModel CRUD
│   └── series.py          ← 系列 CRUD
├── video/
│   └── scanner.py         ← scan_videos, capture_thumb, get_video_duration, get_video_resolution
├── transcode.py           ← ffmpeg 封装: probe(), transcode_to_mp4(), is_browser_compatible()
├── tagger.py              ← 标签 CRUD + duration_tag
├── backup.py              ← JSON dump/restore
└── app/
    ├── video_ingest.py    ← 视频入库工作流
    └── video_repair.py    ← 视频修复工作流（断点续扫）
```

## Video 表完整字段

```
基础:   id, md5(unique), path, file_size, duration_min, thumb, added_at
编码:   vcodec, acodec, bitrate
画面:   width, height, rotate (0/90/180/270 — 手机旋转元数据)
音频:   has_audio, audio_stream_count
字幕:   has_subtitle, subtitle_stream_count
流:     video_stream_count
其他:   quick_hash, notes, favorite
```

## 入库流程 ingest_files()

```
① 文件名校验 (#?&% 跳过)
①b 视频有效性 check_video_valid()
② file_hash() 哈希
③ hashes_exist([fh]) 库内查重 → 重复跳过（只跳这一条）
④ seen_hashes 批内查重
⑤ get_video_duration() + get_video_resolution() → 横/竖屏标签
⑥ assign_bucket() + shutil.move() 迁移到桶
⑦ thumb_path_for() + capture_thumb() 缩略图
⑧ add_one() 写库
⑨ set_tags_for_video() 标签
⑧½ probe() → update_one(vcodec/acodec/width/height/bitrate/rotate/...) + 自动标签:
    编码(h264/hevc/...), 分辨率(4K/2K/1080p/720p/SD),
    旋转角度, 多音轨, 内嵌字幕, 无音频
```

**与图集差异：** 视频逐条独立，一条重复只跳一条。不做弹窗预览。

## 修复流程 repair_library()

```
阶段1（仅首次）: 删失效 + 去重MD5 + 扫描文件列表
阶段2（逐文件）: 哈希 → 匹配MD5 → 更新path/补缩略图/补编码 → 新文件入库
checkpoint: .video_repair_checkpoint.json
```

## 编码探测 probe()

```python
probe(filepath) → {
    "vcodec", "acodec", "width", "height", "duration", "bitrate",
    "size_mb", "has_audio", "has_subtitle", "rotate",
    "video_stream_count", "audio_stream_count", "subtitle_stream_count",
}
```

一次 probe 全存，转码决策零额外 ffprobe。

## 关键 API

```python
# 查询
from components.database.video import find, get_one, hashes_exist, stats

# 入库
from components.app import ingest_files

# 修复
from components.app import video_repair
result = video_repair(on_progress=callback, resume=True/False)

# 编码
from components.transcode import probe, transcode_to_mp4, is_browser_compatible

# 标签自动
from components.database.video import _resolution_tag
_resolution_tag(3840, 2160) → "4K"
```

## 规则

1. 视频走 video.db — `get_session("video")`
2. components/ 不 import ui_qt/ 或 PySide6
3. 耗时操作用 LongWorker
4. 日志用 `logging.getLogger`，禁止 `print()`
