# HLS 自适应流 — MediaVault 全平台播放方案

## 为什么

iOS Safari HTML5 视频缓冲管理差：~10MB 硬上限，缓冲-暂停-请求-恢复循环导致周期性卡顿。SMB 播放顺畅因为持久连接 + 系统级预读，HTTP 渐进下载做不到。

HLS 把视频切成 6 秒 TS 片段，浏览器逐段下载播放，缓冲永远不会空。

## 架构

```
原视频 (任意格式: HEVC/mpegts/MKV/MP4)
     │
  ┌──▼──────┐
  │ HLS 切片 │ ffmpeg -c copy, 不重编码, 72x 速度
  └──┬──────┘
     │
  ┌──▼──────────────────────────┐
  │ {vid}_hls/playlist.m3u8     │
  │ {vid}_hls/seg_000.ts ...    │
  │ 6秒/段, HDD cache 目录        │
  └──┬──────────────────────────┘
     │
  ┌──▼──────┐
  │  nginx   │  sendfile 直出 TS/M3U8
  │  Plyr    │  HLS.js 播放
  └──────────┘
```

## 数据流

```
浏览器 → nginx:80 → FastAPI:8000 (/stream/{vid})
                           │
                    读 DB hls_path
                           │
                    有 → playlist.m3u8 (X-Accel → nginx sendfile)
                    无 → generate_hls() → 写 DB → 返 playlist
                           │
                    /hls/{vid}/seg_NNN.ts → 同上
```

## 关键设计点

### 不分平台
Windows/iOS/Android 全走 HLS，不做 User-Agent 检测。

### 不重编码
`-c copy` 只切容器不重编，保留原始编码。H.264→H.264，HEVC→HEVC。

### 转码降级
HEVC/mpegts 等非 H.264 格式 → repair_record 后台异步转码 → 替换 HLS 片段。

### DB 记录
`videos.hls_path` 存 playlist.m3u8 绝对路径，流端点优先读 DB。

### 路径
```
{库}/cache/{vid}_hls/
├── playlist.m3u8
├── seg_000.ts
└── ...
```

## 端点

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | 主入口，返 M3U8 或 fallback MP4 |
| `/hls/{vid}/{file}` | TS/M3U8 分片 (X-Accel) |

## 对比旧方案

| | MP4 渐进 | HLS |
|------|---------|------|
| iOS | 5 秒断流 | 连续加载 |
| 生成 | NVENC 重编码 | -c copy 切片 12s |
| 平台 | 两套逻辑 | 统一 |
