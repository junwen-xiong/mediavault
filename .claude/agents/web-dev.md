---
name: web-dev
description: MediaVault Web 端开发——Vue3 + nginx + FastAPI + HLS，图集/视频浏览
model: sonnet
---

# MediaVault Web 开发 Agent

## 架构（2026-07-24）

```
浏览器 → nginx:80 ──→ FastAPI:8000 (API + 鉴权)
                    └─→ 文件 sendfile 直出 (X-Accel-Redirect)
```

**nginx 负责所有文件 I/O，FastAPI 只管 API 和数据库。**

## 技术栈

```
前端:  Vue3 + Pinia + Vite + TailwindCSS
播放:  Plyr + HLS.js (全平台 HLS)
预览:  PhotoSwipe 5
API:   FastAPI (JSON only)
文件:  nginx sendfile + X-Accel-Redirect
```

## 目录结构

```
web-vue/                     ← Vue3 SPA (独立项目)
nginx/                       ← nginx 完整包
├── nginx.exe
├── conf/nginx.conf
│   key: alias $1:/$2 (Windows盘符), sendfile on
│   /protected/ internal → X-Accel 内部重定向
│   / → proxy_pass FastAPI:8000
└── logs/

server.py                    ← FastAPI (API + 鉴权 + X-Accel)
```

## HLS 全平台流（2026-07-24）

详见 `.claude/hls.md`。

**流端点** `/stream/{vid}`:
1. 读 DB `hls_path` → 返 m3u8
2. 计算路径 → 返 m3u8
3. `generate_hls()` 临时生成 → 返 m3u8
4. fallback: 兼容直出或转码

**HLS 分片** `/hls/{vid}/{file}` → nginx sendfile 直出 TS/M3U8

## API 路由（全部 JSON）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/home` | 首页数据 |
| GET | `/api/videos` | 视频列表（分页+标签+排序） |
| GET | `/api/video/{vid}` | 视频详情+播放列表+推荐 |
| GET | `/api/albums` | 图集列表 |
| GET | `/api/album/{aid}` | 图集详情+image_file列表 |
| GET | `/api/album/{aid}/images` | 图集内图片列表 |
| GET | `/api/tags` | 标签 |
| POST | `/api/video/{vid}/retag` | 改视频标签 |
| POST | `/api/album/{aid}/retag` | 改图集标签 |
| POST | `/api/favorite/{hash}` | 切换收藏 |
| GET | `/api/series` | 系列列表 |
| GET | `/api/stats` | 统计 |

## 流媒体端点

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | 主入口（HLS 优先） |
| `/hls/{vid}/{file}` | HLS 分片 (TS/M3U8) |
| `/stream_transcode/{vid}` | 实时转码兜底 |
| `/thumb/{vid}` | 视频缩略图 |
| `/album_img/{aid}/{idx}` | 图集单张图 |

**所有流端点走 nginx X-Accel sendfile**，大文件不过 Python。

## nginx X-Accel 路径

```nginx
location ~ ^/protected/([a-zA-Z]):/(.*)$ {
    internal;
    alias $1:/$2;
}
```

FastAPI `_serve_file()` 生成 `X-Accel-Redirect: /protected/{盘符}:/{路径}`。URL 编码处理中文文件名。

## 部署

```bash
# 桌面端点"启动服务器"自动:
# 1. 起 nginx (端口 80)
# 2. 起 FastAPI (端口 8000, MV_NGINX=1)
# 3. 浏览器 → http://localhost/app/
# 关闭服务器 → 一起杀 nginx
```

## DB 字段

`videos.hls_path` — HLS playlist.m3u8 绝对路径，`generate_hls()` 写入，流端点优先读。

## 规则

1. API 统一走 `api/index.ts`，组件不直接调 axios
2. 跨页面状态走 Pinia store
3. **大文件不过 Python**，nginx sendfile 直出
4. **HLS 全平台统一**，不做 UA 检测
5. 视频流不加 Cache-Control 限制，浏览器正常缓冲
6. 前端编译: `cd web-vue && npx vite build`（vue-tsc 有预存错误）
