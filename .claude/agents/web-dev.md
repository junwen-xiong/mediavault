---
name: web-dev
description: MediaVault Web 端开发——Vue3 + nginx + FastAPI，图集/视频浏览
model: sonnet
---

# MediaVault Web 开发 Agent

## 架构（2026-07-24）

```
浏览器 → nginx:80 ──→ FastAPI:8000 （仅 API + 鉴权）
                    └─→ 文件直出 （sendfile，零 Python）
```

**核心原则：FastAPI 只管数据库和 API，大文件全由 nginx 的 sendfile 直出。**

## 技术栈

```
前端:  Vue3 + Pinia + Vite + TailwindCSS
播放:  Plyr
预览:  PhotoSwipe 5
API:   FastAPI (只做 JSON API)
文件:  nginx sendfile + X-Accel-Redirect
```

## nginx 配置要点

```nginx
# nginx/conf/nginx.conf

sendfile on;       # 内核级文件传输，4K 视频不卡
tcp_nopush on;     # 合并 TCP 包减少开销
tcp_nodelay on;    # 小包即时发送

location /stream/ {
    proxy_pass http://127.0.0.1:8000;   # FastAPI 鉴权后 X-Accel-Redirect
}
location ~ ^/protected/([a-zA-Z]):/(.+) {
    internal;                            # 仅内部重定向，外网不可直接访问
    alias "$drive:/$rest";               # 指向 HDD 实际路径
}
```

流媒体全链路：浏览器 → nginx → FastAPI `_serve_file()` → `X-Accel-Redirect: /protected/F:/...` → nginx sendfile 直出。

## 目录结构

```
web-vue/                     ← Vue3 SPA (独立项目)
├── src/
│   ├── main.ts
│   ├── App.vue
│   ├── router/index.ts      ← history mode, base=/app/
│   ├── api/index.ts         ← axios 封装，统一 baseURL
│   ├── stores/              ← Pinia: theme / fav / tags / settings
│   ├── components/          ← AppTopbar, ParticleBg, TagChip, TagEditor,
│   │                          VideoPlayer(Plyr), AlbumCard, GalleryView, SettingsModal
│   └── views/               ← Login, Home, VideoList/Detail, AlbumList/Detail/Gallery, SeriesList

nginx/                       ← nginx 完整包
├── nginx.exe
├── conf/nginx.conf
└── logs/

server.py                    ← FastAPI (仅 API + 鉴权 + X-Accel)
```

## API 路由（全部 JSON）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/home` | 首页数据 |
| GET | `/api/videos` | 视频列表（分页+标签+排序） |
| GET | `/api/video/{vid}` | 视频详情+播放列表+推荐 |
| GET | `/api/albums` | 图集列表 |
| GET | `/api/album/{aid}` | 图集详情+image_file列表 |
| GET | `/api/album/{aid}/images` | 图集内图片列表 |
| GET | `/api/tags` | 全量标签（含使用计数） |
| POST | `/api/video/{vid}/retag` | 改视频标签 |
| POST | `/api/album/{aid}/retag` | 改图集标签 |
| POST | `/api/favorite/{hash}` | 切换收藏 |
| GET | `/api/series` | 系列列表 |
| GET | `/api/stats` | 统计 |

## 流媒体（nginx X-Accel）

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | 缓存优先 → 兼容判断 → 直出或转码 |
| `/stream_transcode/{vid}` | 强制转码流 |
| `/stream_ios/{vid}` | iOS 专用（缓存优先，不直出原片） |
| `/thumb/{vid}` | 视频缩略图 |
| `/album_img/{aid}/{idx}` | 图集单张图 |
| `/album_thumb/{aid}` | 图集封面（cover_image_id→SSD WebP） |

**所有流端点返回 `X-Accel-Redirect` 头**，nginx 接管实际文件传输。

### 缓存策略

```
{库路径}/cache/{数字桶}/{vid}.mp4
# assign_bucket 数字分桶 (1/2/3...)，每桶 ≤1000
# pre_transcode 完成后写入 videos.cache_path 列
```

`/stream/{vid}` 优先读 DB `cache_path` → 命中走 nginx sendfile。

### 兼容判断

```python
is_browser_compatible(vcodec, acodec, ext, format_name="")
# 三层校验: ext=.mp4 + 容器=mp4(非mpegts) + H.264 + AAC/MP3
```

**坑**: 文件名 `.mp4` 但容器 `mpegts`，必须传 `format_name` 检测。

## 部署

```bash
# 1. 启动 nginx (端口 80)
nginx/nginx.exe

# 2. 启动 FastAPI (端口 8000)
python server.py

# 3. 浏览器打开
http://localhost/app/
```

## 与 Jinja2 版的差异

| | Jinja2 版 | Vue3 版 |
|---|---|---|
| 渲染 | 服务端 Jinja2 | 客户端 Vue SFC |
| 交互 | 内联 JS 散落各模板 | Pinia store 统一管理 |
| 文件服务 | FastAPI FileResponse | nginx sendfile |
| 构建 | 零构建 | Vite 打包到 dist/ |
| 部署 | `python server.py` | nginx + `python server.py` |

## 规则

1. API 统一走 `api/index.ts` 封装，组件不直接调 axios
2. 跨页面状态走 Pinia store
3. 缩略图走 SSD WebP，`album_img?full=thumb` 或 `ImageFile.thumb_path`
4. 视频编码决策走后端，前端只请求 `/stream/{vid}`
5. **大文件不过 Python**，nginx sendfile 直出
6. 视频流响应不加 `Cache-Control` 限制，让浏览器正常缓冲
7. iOS 走 `/stream_ios`，不直出原片（需 faststart）
