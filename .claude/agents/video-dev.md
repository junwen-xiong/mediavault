---
name: video-dev
description: MediaVault 视频模块开发——入库/管理/修复/截图/标签/HLS/转码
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
├── models.py              ← Video (+cache_path, +hls_path), VideoTag, VideoTagLink
├── database/
│   ├── session.py         ← get_session("video")
│   ├── video.py           ← SQLModel CRUD + repair_record()
│   └── series.py          ← 系列 CRUD
├── video/
│   └── scanner.py         ← capture_thumb, get_video_duration
├── transcode.py           ← probe(), generate_hls(), pre_transcode(),
│                             is_browser_compatible(), cache_path(),
│                             has_nvenc(), fix_container()
├── tagger.py              ← 标签 CRUD（无时长/张数判定）
├── backup.py              ← JSON dump/restore
└── app/
    ├── video_ingest.py    ← 视频入库工作流
    └── video_repair.py    ← 视频修复工作流（断点续扫）
```

## Video 表完整字段

```
基础:   id, md5(unique), path, file_size, duration_min, thumb, added_at
编码:   vcodec, acodec, bitrate, width, height, rotate
流:     video/audio/subtitle_stream_count, has_audio, has_subtitle
缓存:   cache_path, hls_path
其他:   quick_hash, notes, favorite
```

## 截图（2026-07-24 修订）

**禁止 cv2/OpenCV。** ffmpeg 单帧关键帧跳跃：

```python
capture_thumb(video_path, thumb_path, width=1080)
# ffmpeg -ss 00:00:01 -i video.mp4 -vframes 1 -vf scale=1080:-1 -q:v 3 thumb.jpg
# CPU 关键帧跳跃 ~50ms, 比 GPU 初始化 ~300ms 快
# 多位置试探: 1s → 2s → 60s 跳过黑帧
```

## HLS 自适应流（2026-07-24）

全平台统一 HLS，详见 `.claude/hls.md`。

```python
generate_hls(vid, filepath) → playlist.m3u8 路径 | None
# ffmpeg -c copy -hls_time 6, 72x 速度, 不重编码
# 写入 DB: update_one(vid, hls_path=playlist)
```

**流端点** `/stream/{vid}`:
1. 读 DB `hls_path` → 存在 → 返 `playlist.m3u8`
2. 计算路径 → 存在 → 返
3. `generate_hls()` 临时生成 → 返
4. 兼容判断 → 直出或转码 fallback

## 兼容判断

```python
is_browser_compatible(vcodec, acodec, ext, format_name="") → bool
# 三层: ext=.mp4 + 容器=mp4(非mpegts) + H.264 + AAC/MP3
# format_name 必传，检测 mpegts 伪装
```

## 缓存策略

```
{库}/cache/{vid}.mp4      ← MP4 缓存 (NVENC 转码生成)
{库}/cache/{vid}_hls/     ← HLS 分片 ( -c copy 切片)
  ├── playlist.m3u8
  └── seg_000.ts ...
```

## GPU 转码 & 增强

### NVENC (需驱动 ≥610.74)
```
ffmpeg -i src -vf {滤镜} -c:v h264_nvenc -preset p4 -cq 34 \
  -c:a aac -b:a 128k -movflags +faststart dst
24x 实时
```

### GPU 增强设置 (prefs.json → gpu_enhance)
```json
{"enabled": false, "sharpen": true, "deband": true,
 "denoise": false, "old_mode": false, "frame_interp": false}
```

`_build_vf()` 读设置组合滤镜链。`old_mode` 用户勾选。
未开启时只做基础缩放。

### 并发控制
```python
_transcode_sem = BoundedSemaphore(2)  # 最多同时 2 个 ffmpeg
```

## 修复流程 repair_record()

```
① 查记录 → ② 文件存在 → ③ 有效性检测
④ 补 md5/quick_hash/file_size/duration
④ 补 thumb (ffmpeg, 1080px)
④ 补编码: probe() → codec/标签
⑤ generate_hls() → -c copy 切片 (72x)
⑥ 不兼容编码? → pre_transcode() 后台异步转码
```

### pre_transcode(wait, cancel_event)
```
wait=False: 后台线程，Semaphore(2) 排队
wait=True:  同步阻塞，Popen + cancel_event 可取消
```

## 流端点

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | HLS 优先 → fallback MP4 |
| `/hls/{vid}/{file}` | TS/M3U8 分片 (X-Accel) |
| `/stream_transcode/{vid}` | 实时转码 |

所有流文件经 nginx X-Accel sendfile 直出。

## 容器修复

```python
fix_container(filepath) → str | None
# ffmpeg -fflags +genpts -i src -c copy -map 0 dst
# 纯 remux, 修复损坏的元数据
```

## 规则

1. 视频走 video.db — `get_session("video")`
2. components/ 不 import ui_qt/ 或 PySide6
3. 截图用 ffmpeg，**禁止 cv2**
4. GPU 转码需驱动 ≥610.74 (NVENC API 13.1)
5. 兼容判断必传 format_name，检测 mpegts
6. HLS 全平台统一，不做平台检测
7. 转码用 background thread + Semaphore(2)
