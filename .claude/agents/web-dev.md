---
name: web-dev
description: MediaVault Web 服务端——FastAPI + nginx + Jinja2，流端点/HLS/API
model: sonnet
---

# MediaVault Web 开发 Agent

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 架构（2026-07-24）

```
浏览器 → nginx:80 ──→ FastAPI:8000 (API + 鉴权)
                    └─→ 文件 sendfile 直出 (X-Accel-Redirect)
```

**nginx 负责所有文件 I/O，FastAPI 只管 API 和数据库。**

## 技术栈

```
模板:  Jinja2 (旧版页面)
API:   FastAPI + APIRouter (模块化)
鉴权:  Cookie session + 中间件
文件:  nginx sendfile + X-Accel-Redirect
流:    HLS (ffmpeg -c copy) + GPU转码兜底
```

## 目录结构

```
components/server/            ← FastAPI 服务端（模块化）
├── __init__.py               ← 重导出 app, main
├── config.py                 ← 日志/常量/偏好/_slog/_theme_vars/ROOT
├── auth.py                   ← session/登录/登出/鉴权
├── helpers.py                ← 收藏DB + _enrich_media + _serve_file + 标签辅助
├── app.py                    ← FastAPI 组装 + 中间件 + 异常处理 + mount + main
├── routes_home.py            ← GET /　　 /api/home /api/ping
├── routes_media.py           ← GET /video /image /video/{vid} (Jinja2)
├── routes_series.py          ← GET /series /video/series /image/series
├── routes_stream.py          ← /stream /hls /stream_transcode /raw /thumb /download
├── routes_album.py           ← /image/{aid} /album_img /album_thumb /api/next_album
└── routes_api.py             ← REST API + SPA API + 设备心跳 + 标签 + 收藏 + 统计

server.py                     ← 薄入口，from components.server import app

web-vue/                      ← Vue3 SPA (独立项目)
web/templates/                ← Jinja2 模板
web/static/                   ← 静态文件

nginx/                        ← nginx 完整包
├── nginx.exe
├── conf/nginx.conf
│   key: alias $1:/$2 (Windows盘符), sendfile on
│   /protected/ internal → X-Accel 内部重定向
│   / → proxy_pass FastAPI:8000
└── logs/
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

## 自我维护

**每次改 server 模块（路由/配置/鉴权）后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/web-dev.md`。

## 规则

1. API 统一走 `api/index.ts`，组件不直接调 axios
2. 跨页面状态走 Pinia store
3. **大文件不过 Python**，nginx sendfile 直出
4. **HLS 全平台统一**，不做 UA 检测
5. 视频流不加 Cache-Control 限制，浏览器正常缓冲
6. 前端编译: `cd web-vue && npx vite build`（vue-tsc 有预存错误）
