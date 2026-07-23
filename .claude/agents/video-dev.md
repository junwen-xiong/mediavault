---
name: video-dev
description: MediaVault 视频模块开发——入库/管理/修复/截图/标签/编码探测/转码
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
│   ├── video.py           ← SQLModel CRUD + repair_record()
│   └── series.py          ← 系列 CRUD
├── video/
│   └── scanner.py         ← scan_videos, capture_thumb, get_video_duration, get_video_resolution
├── transcode.py           ← probe(), cache_path(), pre_transcode(), is_browser_compatible()
├── tagger.py              ← 标签 CRUD + duration_tag
├── backup.py              ← JSON dump/restore
└── app/
    ├── video_ingest.py    ← 视频入库工作流
    └── video_repair.py    ← 视频修复工作流（断点续扫 + 批量预转码）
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

## 截图（2026-07-24 修订）

**不要再引入 cv2/OpenCV 做截图。** HEVC 视频 cv2 解不了，静默失败。

用 ffmpeg 单帧截图，CPU 关键帧跳跃：

```python
# video/scanner.py — capture_thumb()
ffmpeg -ss 00:00:01 -i video.mp4 -vframes 1 -vf scale=1080:-1 -q:v 3 thumb.jpg
#       ↑ -i 前面 = 关键帧跳跃，不从头解码
#       ↓ scale=1080:-1 = 内联缩放到 1080px 宽
#       ↓ -vframes 1 = 只取一帧
#       ↓ -q:v 3 = 高质量 JPEG (~200KB)
```

**为什么单帧不用 GPU?** RTX 5070 初始化 CUDA 上下文 ~300ms，软件解码关键帧 ~50ms。CPU 反而快 4 倍。
**多位置试探**: 1s → 2s → 60s，跳过片头黑帧。文件 <1KB 视为黑帧，试下一个位置。

## 入库流程 ingest_files()

```
① 文件名校验 (#?&% 跳过)
①b 视频有效性 check_video_valid()
② file_hash() 哈希
③ hashes_exist([fh]) 库内查重 → 重复跳过（只跳这一条）
④ seen_hashes 批内查重
⑤ get_video_duration() + get_video_resolution() → 横/竖屏标签
⑥ assign_bucket() + shutil.move() 迁移到桶
⑦ thumb_path_for() + capture_thumb() 缩略图（ffmpeg）
⑧ add_one() 写库
⑨ set_tags_for_video() 标签
⑧½ probe() → update_one(vcodec/acodec/width/height/bitrate/rotate/...) + 自动标签:
    编码(h264/hevc/...), 分辨率(4K/2K/1080p/720p/SD),
    旋转角度, 多音轨, 内嵌字幕, 无音频
```

## 转码 + 缓存（2026-07-24 新增）

### 兼容判断

```python
is_browser_compatible(vcodec, acodec, ext) → bool
# 只有 MP4 + H.264 + AAC(or MP3) 直出，其余全部走转码
```

### 缓存策略

```
{库路径}/cache/{桶字母}/{vid}.mp4
# 桶字母跟视频源文件一致（a-z），每桶 ≤1000
# 例: F:/MediaLibrary/cache/a/v202607210008171444.mp4
```

### GPU 转码（NVENC, 需驱动 ≥610.74）

```
ffmpeg -i src -vf {自适滤镜} -c:v h264_nvenc -preset p4 -cq 26 \
  -c:a aac -b:a 128k -movflags +faststart dst
# 24x 实时速度
```

### 自适应画质增强

`_is_old_anime(width, height, vcodec, bitrate)` 综合判定：

| 信号 | 阈值 |
|------|------|
| 老编码 | mpeg4/wmv/flv/vc1/realvideo/... |
| 4:3 画面比 | 1.30≤ar≤1.40 且 ≤576p |
| 极低分辨率 | ≤360p |
| 极低码率 | <300kbps |

滤镜链按判定结果选：

| 类型 | 滤镜 |
|------|------|
| **老番** | pp(去块) → hqdn3d(强去噪) → unsharp(强锐化) → 576p→720p/其余→1080p |
| **≤720p** | hqdn3d(中去噪) → unsharp(中锐化) → 1080p |
| **≤1080p** | deband(去色带) → unsharp(轻锐化) → 1080p |
| **>1080p** | 只缩放不增强 |

### 并发控制

```python
_transcode_sem = BoundedSemaphore(2)  # 最多同时 2 个 ffmpeg
# 批量修复几千个视频时排队，不崩
```

## 修复流程 repair_library()

```
阶段1（仅首次）: 删失效 + 去重MD5 + 扫描文件列表
阶段2（逐文件）: 哈希 → 匹配MD5 → 更新path/补缩略图/补编码 → 新文件入库
  → 不兼容编码? 自动 pre_transcode() → cache/{桶}/{vid}.mp4
checkpoint: .video_repair_checkpoint.json
```

### 单条修复 repair_record()

```
① 查记录 get_one(vid)
② 检查文件是否存在
③ check_video_valid() 检测是否损坏
④ 补 md5 / quick_hash / file_size
④ 补 duration
④ 补 thumb 截图 (ffmpeg, 1080px)
④ 补编码: probe() → vcodec/acodec/width/height/bitrate/...
④ 补自动标签: hevc/4K/横屏/多音轨/...
④ 补横竖屏标签
⑤ pre_transcode(vid, fp, vcodec, acodec, width, height, bitrate)
   → is_browser_compatible? 跳过
   → cache 已存在? 跳过
   → 否则后台线程转码（最多2并发）
```

## 编码探测 probe()

```python
probe(filepath) → {
    "vcodec", "acodec", "width", "height", "duration", "bitrate",
    "size_mb", "has_audio", "has_subtitle", "rotate",
    "video_stream_count", "audio_stream_count", "subtitle_stream_count",
}
# 一次 probe 全存，转码决策零额外 ffprobe
```

## 关键 API

```python
# 查询
from components.database.video import find, get_one, hashes_exist, stats

# 入库
from components.app import ingest_files

# 修复
from components.app import video_repair
result = video_repair(on_progress=callback, resume=True/False)

# 编码探测
from components.transcode import probe, pre_transcode, is_browser_compatible

# 转码缓存
from components.transcode import cache_path, clear_cache
dst = cache_path(vid, filepath)  # → {库}/cache/{桶}/{vid}.mp4

# 截图（用 ffmpeg，不用 cv2）
from components.video.scanner import capture_thumb
capture_thumb(video_path, thumb_path, width=1080)

# 标签自动
from components.database.video import _resolution_tag
_resolution_tag(3840, 2160) → "4K"
```

## 规则

1. 视频走 video.db — `get_session("video")`
2. components/ 不 import ui_qt/ 或 PySide6
3. 耗时操作用 LongWorker；转码用 background thread + Semaphore
4. 日志用 `logging.getLogger`，禁止 `print()`
5. **截图用 ffmpeg，禁止 cv2** — HEVC 解码兼容性差
6. GPU 转码需驱动 ≥610.74 (NVENC API 13.1)
7. 单帧截图用 CPU（比 GPU 初始化快），批量转码用 GPU
