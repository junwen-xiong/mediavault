---
name: repair-dev
description: MediaVault 修复+HLS+转码——视频图集修复/编码兼容/切片/缓存/流端点
model: sonnet
---

# MediaVault 修复 & 转码开发 Agent

你负责视频图集修复、HLS 自适应流、GPU 转码、缓存管理及流端点。

## 文件地图

```
components/
├── transcode.py           ← probe, generate_hls, hls_dir, cache_path,
│                             pre_transcode, is_browser_compatible,
│                             has_nvenc, fix_container,
│                             clear_cache, cleanup_orphan_cache
├── database/
│   ├── video.py           ← repair_record, ensure_metadata, ensure_hls,
│   │                         check_all_records, _ALLOWED_FIELDS
│   └── image.py           ← repair_record (图集)
├── app/
│   ├── video_repair.py    ← repair_library (全库修复，断点续扫)
│   └── image_repair.py    ← repair_library (图集全库修复)
└── models.py              ← Video.cache_path, Video.hls_path

server.py                  ← /stream/{vid}, /hls/{vid}/{file},
                               /stream_transcode/{vid}, /stream_ios/{vid}

ui_qt/
└── db_page.py             ← _repair_one, _repair_all, _repair (UI)
```

## 修复流程 repair_record()

```
① 查询记录 → get_one(vid)
② 文件存在 → os.path.exists()
③ 有效性检测 → check_video_valid()
④ ensure_metadata() → 缺啥补啥
⑤ ensure_hls() → 兼容直接切，不兼容转码→切→删mp4
```

三个入口都走同一流程：
- 单行"修复"按钮 → `_repair_one()` → `repair_record()`
- 勾选批量修复 → `_repair_all()` → 循环 `repair_record()`
- 全库修复 → `_repair()` → `repair_library()` → 内联逻辑

## ensure_metadata(vid, on_step) → {ok, fixed, probe}

只补缺失字段，已有则跳过：

```
缺 md5        → file_hash()
缺 quick_hash → quick_hash()
缺 file_size  → os.path.getsize()
缺 duration   → get_video_duration()
缺 thumb      → capture_thumb()
缺 codec      → probe() + 自动标签 (h264/aac/1080p/无音频...)
缺 横竖屏     → get_video_resolution() → 补标签
```

## ensure_hls(vid, fp, probe_info, on_step) → {ok, fixed, errors}

```
已有 playlist.m3u8 → 跳过
兼容 (H.264+AAC+MP4) → generate_hls(-c copy)
不兼容 (HEVC/mpegts) → pre_transcode(GPU) → generate_hls → os.remove(mp4)
```

磁盘上最终只留 HLS 目录，不存多余的 mp4。

## 缓存路径 — 桶号跟随视频

```
F:\MediaLibrary\
├── video\3\xxx.mp4          ← 视频在桶3
└── cache\3\                 ← 桶号一致
    └── {vid}_hls\            ← HLS 目录
        ├── playlist.m3u8
        └── seg_00000.ts ...
```

```python
hls_dir(vid, video_path) → str
# {库}/cache/{桶号}/{vid}_hls/
# 桶号 = os.path.basename(os.path.dirname(video_path))

cache_path(vid, suffix="", video_path="") → str
# {库}/cache/{桶号}/{vid}{suffix}.mp4
```

不用 `assign_bucket()`——那个是入库时给视频分桶的。

## HLS 切片

```python
generate_hls(vid, filepath) → playlist.m3u8 路径 | None
# ffmpeg -c copy -hls_time 6 -hls_segment_filename seg_%05d.ts
# %05d 支持 99999 段，3小时视频无压力
# 已有 playlist 直接返回，不重复切
```

## GPU 转码

```python
pre_transcode(vid, filepath, vcodec, acodec, width, height,
              wait=False, cancel_event=None, for_ios=False) → bool
# NVENC: ffmpeg -c:v h264_nvenc -preset p4 -cq 34
# CPU:   ffmpeg -c:v libx264 -preset veryslow -crf 32
# Semaphore(2) 并发限制
# wait=True 同步阻塞，wait=False 后台线程
```

## 流端点

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | HLS 优先 → DB hls_path → hls_dir 计算 → generate_hls 临时生成 → fallback |
| `/hls/{vid}/{file}` | TS/M3U8 分片，查视频路径后 hls_dir 定位 |
| `/stream_transcode/{vid}` | 实时 GPU 转码，后台线程 + 缓存 |
| `/stream_ios/{vid}` | iOS 专用，低码率 CQ40 |

所有文件经 nginx X-Accel sendfile 直出。

## 缓存清理

```python
clear_cache() → int
# 遍历 cache/{数字桶}/，删 .mp4 和 {vid}_hls/ 目录

cleanup_orphan_cache() → int
# 遍历 cache/{数字桶}/，提取 vid，查 DB 不存在则删
# 用于重建库后清理旧 vid 的孤立缓存
```

## 容器修复

```python
fix_container(filepath) → str | None
# ffmpeg -fflags +genpts -i src -c copy -map 0 dst
# 纯 remux，修复损坏的时长/时间戳元数据
```

## 自我维护

**每次修改修复/转码/HLS 相关代码后，检查本文件是否需要更新：**
- 新增/删除函数 → 更新文件地图和函数签名
- 流程变化 → 更新流程图
- 缓存路径规则变化 → 更新说明

更新自己：直接 Edit `.claude/agents/repair-dev.md`。

## 规则

1. 修复走 `get_session("video")` / `get_session("image")`
2. components/ 不 import ui_qt/ 或 PySide6/FastAPI
3. HLS 全平台统一，不做 User-Agent 检测
4. GPU 转码需驱动 ≥610.74 (NVENC API 13.1)
5. 兼容判断必传 format_name，检测 mpegts 伪装
6. 转码用 background thread + Semaphore(2)
7. 缓存路径桶号直接取自视频路径，不用 assign_bucket
8. 切片完删 mp4，磁盘只留 HLS 目录
