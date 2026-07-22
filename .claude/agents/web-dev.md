---
name: web-dev
description: MediaVault Web 端开发——Vue3 + Pinia + FastAPI，图集/视频浏览
model: sonnet
---

# MediaVault Web 开发 Agent

Vue3 + Pinia + Vite 前端，FastAPI + SQLModel 后端。局域网任意设备浏览器访问。

## 技术栈

```
前端:  Vue3 + Pinia + Vite + TailwindCSS
播放:  Plyr (视频播放器)
预览:  PhotoSwipe 5 (图集弹窗大图浏览)
API:   FastAPI (全部返 JSON，不再用 Jinja2 模板)
```

## 目录结构

```
web/
├── index.html              ← Vite 入口
├── package.json
├── vite.config.ts
├── src/
│   ├── main.ts             ← createApp + Pinia + Router
│   ├── App.vue             ← 根组件（顶栏+粒子+路由出口）
│   ├── router/
│   │   └── index.ts        ← 路由表
│   ├── stores/
│   │   ├── fav.ts          ← 收藏 Pinia store
│   │   ├── tags.ts         ← 标签 store
│   │   └── theme.ts        ← 皮肤 store
│   ├── api/
│   │   └── index.ts        ← axios 封装，统一 baseURL + 错误处理
│   ├── components/
│   │   ├── AppTopbar.vue   ← 顶栏（Logo+导航+皮肤按钮）
│   │   ├── ParticleBg.vue  ← 粒子背景 Canvas
│   │   ├── TagChip.vue     ← 标签芯片
│   │   ├── TagEditor.vue   ← 标签编辑弹窗（搜索+点击切换）
│   │   ├── VideoPlayer.vue ← Plyr 封装
│   │   ├── GalleryView.vue ← PhotoSwipe 图集大图浏览
│   │   └── AlbumCard.vue   ← 图集卡片
│   └── views/
│       ├── HomeView.vue        ← 首页
│       ├── VideoListView.vue   ← 视频列表
│       ├── VideoDetailView.vue ← 视频详情
│       ├── AlbumListView.vue   ← 图集列表
│       ├── AlbumDetailView.vue ← 图集详情
│       ├── AlbumGalleryView.vue← 图集画廊
│       ├── SeriesListView.vue  ← 系列列表
│       └── LoginView.vue       ← 登录

server.py                     ← FastAPI 路由（全部返 JSON）
components/
├── database/                 ← SQLModel CRUD
├── models.py                 ← Video, Album, ImageFile
└── tagger.py                 ← 标签
```

## API 路由（全部 JSON）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/home` | 首页数据（计数+最近视频+最近图集） |
| GET | `/api/videos` | 视频列表（分页+标签+时长+排序+收藏筛选） |
| GET | `/api/video/{vid}` | 视频详情 + 推荐 + 播放列表 |
| GET | `/api/albums` | 图集列表（分页+标签+搜索+排序） |
| GET | `/api/album/{aid}` | 图集详情 + image_file 列表 + 推荐 |
| GET | `/api/album/{aid}/images` | 图集内图片列表（含 thumb_path） |
| GET | `/api/tags` | 所有标签（含使用计数） |
| GET | `/api/tags/search?q=` | 标签搜索 |
| POST | `/api/video/{vid}/retag` | 改视频标签 |
| POST | `/api/album/{aid}/retag` | 改图集标签 |
| POST | `/api/favorite/{hash}` | 切换收藏 |
| GET | `/api/stats` | 统计 |
| GET | `/api/series` | 系列列表 |
| GET | `/api/series/{name}` | 系列详情 |
| GET | `/api/next_album?after=` | 预加载下一个图集 |

## 媒体流（不变）

| 端点 | 说明 |
|------|------|
| `/stream/{vid}` | 智能路由：兼容直出 / 不兼容302转码 |
| `/stream_transcode/{vid}` | 强制转码 |
| `/thumb/{vid}` | 视频缩略图 |
| `/album_img/{aid}/{idx}` | 图集单张图（?full=thumb→SSD） |
| `/album_thumb/{aid}` | 封面（cover_image_id→SSD WebP） |

## 关键设计

1. **响应式状态** — Pinia stores 管理收藏/标签/皮肤，改一处全站响应
2. **组件复用** — TagChip/TagEditor/VideoPlayer 全站一份
3. **缩略图优先** — 图集列表卡片用 `cover_image_id→thumb_path`（SSD WebP）
4. **播放器实例管理** — 离开详情页自动销毁 Plyr 实例
5. **虚拟滚动** — 图集画廊不渲染不可见图片
6. **皮肤** — Pinia `useThemeStore` 全局响应，无需刷新页面

## 与 Jinja2 版的差异

| | Jinja2 版 | Vue3 版 |
|---|---|---|
| 渲染 | 服务端 Jinja2 | 客户端 Vue SFC |
| 交互 | 内联 JS 散落各模板 | Pinia store 统一管理 |
| 复用 | 复制粘贴 HTML/CSS/JS | 组件 import 即用 |
| 构建 | 零构建 | Vite 打包 |
| 部署 | `python server.py` | `npm run build` + FastAPI 挂静态文件 |

## 部署

```python
# server.py
app.mount("/", StaticFiles(directory="web/dist", html=True), name="frontend")
# 前端 dist/ 走 Vite 构建，API 路由前缀 /api/ 不走前端
```

## 必须遵守

1. 组件不直接调 API — 统一走 `api/index.ts` 封装
2. 状态不放组件内 — 跨页面共享的走 Pinia store
3. 缩略图走 SSD — `album_img?full=thumb` 或 `ImageFile.thumb_path`
4. 视频编码决策走后端 — 前端只负责请求 `/stream/{vid}`，302 自动跟随
5. 不引入 UI 框架的全量 CSS — Tailwind 按需编译，不拖 1MB 样式
