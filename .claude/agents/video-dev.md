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
├── models.py              ← Video (+cache_path), VideoTag, VideoTagLink, VideoSeriesItem
├── database/
│   ├── session.py         ← get_session("video")
│   ├── video.py           ← SQLModel CRUD + repair_record()
│   └── series.py          ← 系列 CRUD
├── video/
│   └── scanner.py         ← scan_videos, capture_thumb, get_video_duration
├── transcode.py           ← probe(), pre_transcode(), is_browser_compatible(),
│                             cache_path(), fix_container(), has_nvenc()
├── tagger.py              ← 标签 CRUD
├── backup.py              ← JSON dump/restore
└── app/
    ├── video_ingest.py    ← 视频入库工作流
    └── video_repair.py    ← 视频修复工作流（断点续扫 + 兼容性转码）
```

## Video 表完整字段

```
基础:   id, md5(unique), path, file_size, duration_min, thumb, added_at
编码:   vcodec, acodec, bitrate
画面:   width, height, rotate (0/90/180/270)
音频:   has_audio, audio_stream_count
字幕:   has_subtitle, subtitle_stream_count
流:     video_stream_count
缓存:   cache_path            ← HDD 转码缓存路径，pre_transcode 完成后写入
其他:   quick_hash, notes, favorite
```

## 截图（2026-07-24 修订）

**禁止 cv2/OpenCV。** HEVC 解码失败静默返回，截图无效。

用 ffmpeg，CPU 单帧关键帧跳跃：

```
ffmpeg -ss 00:00:01 -i video.mp4 -vframes 1 -vf scale=1080:-1 -q:v 3 thumb.jpg
#       ↑ -i 前面 = 关键帧跳跃，<100ms
#       ↓ scale=1080:-1 = 内联缩放
#       ↓ -vframes 1 = 只取一帧
#       ↓ -q:v 3 = 高质量 JPEG
```

**单帧不用 GPU**: CUDA 初始化 ~300ms，CPU 软件解码 ~50ms。多位置试探跳过黑帧。

## 兼容判断

```python
is_browser_compatible(vcodec, acodec, ext, format_name="") → bool
# 三层校验:
#   1. 扩展名 == .mp4
#   2. 容器格式含 mp4（_probe_format 检测，排除 mpegts 伪装）
#   3. 视频 H.264 + 音频 AAC/MP3
# 全满足才直出，否则走转码
```

**坑**: 文件名 `.mp4` 但实际容器是 `mpegts`，浏览器播不了。`is_browser_compatible` 必须传 `format_name`。

## 转码 + 缓存

### 缓存策略

```
{库路径}/cache/{数字桶}/{vid}.mp4
# assign_bucket 分桶 (1/2/3...)，每桶 ≤1000
# 例: F:/MediaLibrary/cache/1/v202607210008171444.mp4
```

`cache_path` 写入 `videos.cache_path` 列，服务端优先读 DB，fallback 计算路径。

### GPU 转码（NVENC, 需驱动 ≥610.74）

```
ffmpeg -i src -vf {滤镜} -c:v h264_nvenc -preset p4 -cq 26 \
  -c:a aac -b:a 128k -movflags +faststart dst
# 24x 实时
```

CPU fallback: `libx264 -preset veryslow -crf 22`

### GPU 增强（全局设置，独立于修复）

设置页 → `prefs.json` → `gpu_enhance`:

```json
{
  "enabled": false,     // 全局开关
  "sharpen": true,      // 锐化
  "deband": true,       // 去色带
  "denoise": false,     // 去噪
  "old_mode": false,    // 老番模式（强去噪+强锐化）
  "frame_interp": false // 补帧 24→60fps（暂未实现）
}
```

`_build_vf()` 按设置组合滤镜链。`old_mode` 由用户勾选，不做自动检测。
未开启时只做基础缩放 `scale=1920:1080`。

### 并发控制

```python
_transcode_sem = BoundedSemaphore(2)  # 最多同时 2 个 ffmpeg
```

## 容器修复

```python
fix_container(filepath) → str | None
# ffmpeg -fflags +genpts -i src -c copy -map 0 dst
# 纯 remux 不重编码，修复损坏的时长/时间戳/编辑列表
# 适用: MP4 头部元数据损坏
```

## 修复流程

### repair_record() 单条修复

```
① 查记录 → ② 文件存在 → ③ 有效性检测
④ 补 md5 / quick_hash / file_size / duration
④ 补 thumb 截图 (ffmpeg, 1080px)
④ 补编码: probe() → vcodec/acodec/width/height/bitrate/...
④ 补自动标签
⑤ 兼容性转码: is_browser_compatible? 跳过 : pre_transcode()
```

### repair_library() 批量修复

```
阶段1（首次）：删失效 + 去重MD5 + 扫描文件列表
阶段2（逐文件）：哈希 → 匹配 → 更新/入库 → 兼容性转码
checkpoint: .video_repair_checkpoint.json
```

## 流媒体端点

### /stream/{vid}
```
1. 读 DB cache_path → 存在 → 返回缓存 (Cache-Control: no-cache)
2. 计算 cache_path → 存在 → 返回缓存
3. is_browser_compatible(vc, ac, ext, format_name) → 兼容? → 直出原片
4. 不兼容 → 302 → /stream_transcode/{vid}
```

### /stream_transcode/{vid}
```
1. cache_path 存在 → 返回缓存 (Cache-Control: no-cache)
2. 后台 ffmpeg 转码 → 同时返回原片
```

**所有视频流响应必须 `Cache-Control: no-cache, no-store`**——浏览器缓存 mpegts 原片会导致播放失败。

## 编码探测 probe()

```python
probe(filepath) → {
    "vcodec", "acodec", "width", "height", "duration", "bitrate",
    "size_mb", "has_audio", "has_subtitle", "rotate",
    "video_stream_count", "audio_stream_count", "subtitle_stream_count",
    "format_name",   ← 容器格式名 (mov,mp4,... / mpegts)
}
```

`_probe_format(filepath)` — 轻量版，只查容器格式。

## 关键 API

```python
# 查询
from components.database.video import find, get_one, hashes_exist, stats

# 修复
from components.database.video import repair_record       # 单条
from components.app import video_repair                   # 批量

# 转码
from components.transcode import (
    probe, pre_transcode, is_browser_compatible,
    cache_path, clear_cache, has_nvenc, fix_container,
)

# 截图
from components.video.scanner import capture_thumb, thumb_path_for
capture_thumb(video_path, thumb_path, width=1080)

# 缓存路径
dst = cache_path(vid)  # → {库}/cache/{数字桶}/{vid}.mp4
```

## 规则

1. 视频走 video.db — `get_session("video")`
2. components/ 不 import ui_qt/ 或 PySide6
3. 耗时操作用 LongWorker；转码用 background thread + Semaphore(2)
4. 日志用 `logging.getLogger`，禁止 `print()`
5. **截图用 ffmpeg，禁止 cv2**
6. GPU 转码需驱动 ≥610.74 (NVENC API 13.1)
7. 单帧截图用 CPU，批量转码用 GPU
8. **兼容判断必传 format_name**，检测 mpegts 伪装
9. **视频流响应加 Cache-Control: no-cache**，禁浏览器缓存
10. 存量子视频跑修复即可填充 codec/标签/thumb，不需要重新入库
