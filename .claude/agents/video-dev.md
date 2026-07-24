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
│                             is_browser_compatible(), cache_path(), hls_dir(),
│                             has_nvenc(), fix_container(),
│                             clear_cache(), cleanup_orphan_cache()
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

## 缓存路径 — 桶号跟随视频

缓存和 HLS 的桶号直接取自视频路径，与视频存储桶一致：

```
F:\MediaLibrary\
├── video\3\xxx.mp4          ← 视频在桶3
├── cache\3\
│   ├── {vid}.mp4            ← 转码缓存（同桶）
│   └── {vid}_hls\           ← HLS 切片（同桶）
│       ├── playlist.m3u8
│       └── seg_00000.ts
```

```python
cache_path(vid, suffix="", video_path="") → str
# {库}/cache/{桶号}/{vid}{suffix}.mp4
# 桶号 = os.path.basename(os.path.dirname(video_path))
# video_path 不传时默认桶 "1"

hls_dir(vid, video_path="") → str
# {库}/cache/{桶号}/{vid}_hls/
# 桶号同上
```

不再使用 `assign_bucket()`（那个是入库时给视频文件分桶用的，不适合缓存路径）。

## HLS 自适应流（2026-07-24）

全平台统一 HLS，`-c copy` 不重编码，6秒/段。详见 `.claude/hls.md`。

```python
generate_hls(vid, filepath) → playlist.m3u8 路径 | None
# ffmpeg -c copy -hls_time 6 -hls_segment_filename seg_%05d.ts
# %05d 支持 99999 段，3小时视频无压力
# 已有 playlist.m3u8 直接返回，不重复切
# 写入 DB: update_one(vid, hls_path=playlist)
```

**流端点** `/stream/{vid}`:
1. 读 DB `hls_path` → 存在 → 返 `playlist.m3u8`
2. `hls_dir(vid, r["path"])` 计算路径 → 存在 → 返
3. `generate_hls()` 临时生成 → 返
4. 兼容判断 → 直出或转码 fallback

## 兼容判断

```python
is_browser_compatible(vcodec, acodec, ext, format_name="") → bool
# 三层: ext=.mp4 + 容器=mp4(非mpegts) + H.264 + AAC/MP3
# format_name 必传，检测 mpegts 伪装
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
⑤ HLS切片: generate_hls() → -c copy (已有则跳过)
⑤ 后台转码: 不兼容编码 → pre_transcode() 异步
```

步骤通过 `on_step(msg)` 回调上报到 UI 状态栏。

### pre_transcode(video_path 传桶号)
```
wait=False: 后台线程，Semaphore(2) 排队
wait=True:  同步阻塞，Popen + cancel_event 可取消
cache_path 桶号跟随视频，确保与 HLS 同目录。
```

## 流端点

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | HLS 优先 → fallback MP4 |
| `/hls/{vid}/{file}` | TS/M3U8 分片 (X-Accel) |
| `/stream_transcode/{vid}` | 实时转码 |

所有流文件经 nginx X-Accel sendfile 直出。

## 缓存清理

```python
clear_cache() → int
# 遍历 cache/{数字桶}/，删 .mp4 文件和 {vid}_hls/ 目录

cleanup_orphan_cache() → int
# 遍历 cache/{数字桶}/，提取 vid，查 DB 不存在则删
# 用于重建库后清理旧 vid 的孤立缓存
```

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
8. 缓存路径桶号直接取自视频路径，不用 assign_bucket
