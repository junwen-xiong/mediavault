---
name: web-vue-dev
description: MediaVault Vue3 前端开发——Vite + Pinia + TailwindCSS + HLS，图集/视频浏览 SPA
model: sonnet
---

# MediaVault Vue3 Web 前端开发

## 项目位置

`web-vue/` — 独立的 Vue3 SPA 项目。构建后 `dist/` 由 FastAPI 挂载到 `/app/`，nginx 代理。

## 开发流程

```bash
cd web-vue
npm run dev       # Vite 热更新 → http://localhost:5173/app/
npx vite build    # 生产构建 → dist/ (跳过 vue-tsc, 有预存 TS 错误)
```

## 技术栈

```
Vue3 + TypeScript + Vite
Pinia (状态管理)
Vue Router (history mode, base=/app/)
TailwindCSS 4 (@tailwindcss/vite)
Axios (API)
Plyr + HLS.js (视频播放，全平台 HLS)
```

## 目录结构

```
web-vue/src/
├── main.ts / App.vue / style.css
├── router/index.ts          ← base=/app/, localStorage 登录守卫
├── api/index.ts             ← axios + 全部 API 类型
├── stores/                  ← Pinia: theme / fav / tags / settings
├── components/
│   ├── AppTopbar.vue        ← 顶栏 Logo+导航+皮肤+登出
│   ├── ParticleBg.vue       ← Canvas 粒子
│   ├── TagChip.vue          ← 标签芯片
│   ├── TagEditor.vue        ← 标签编辑面板
│   ├── VideoPlayer.vue      ← Plyr + HLS.js (playsinline preload=auto)
│   ├── AlbumCard.vue        ← 图集卡片
│   └── SettingsModal.vue    ← 设置弹窗
└── views/                   ← Login, Home, VideoList/Detail,
                                AlbumList/Detail/Gallery, SeriesList, NotFound
```

## 视频播放（2026-07-24 HLS）

```html
<video playsinline preload="auto" controls crossorigin>
```
- `playsinline`: iOS 内联播放不强制全屏
- `preload="auto"`: 预加载元数据
- HLS.js 自动处理 m3u8 播放列表

流 URL: `/stream/{vid}` → 后端返 HLS playlist.m3u8（全平台统一）

## 设计系统

- 暗色底 + 粒子 Canvas + 毛玻璃 backdrop-filter
- 虹彩 Logo: Cinzel Decorative 8色对角渐变
- 场景色系: 视频蓝 #60a5fa, 图集琥珀 #e9a040, 标签紫 #a855f7
- CSS 变量: --bg, --surface, --card, --border, --text 等，皮肤弹窗切换

## 路由

| 路径 | 页面 |
|------|------|
| `/app/` | 首页 |
| `/app/login` | 登录 |
| `/app/video` | 视频列表 |
| `/app/video/{vid}` | 视频详情+播放 |
| `/app/album` | 图集列表 |
| `/app/album/{aid}` | 图集详情 |
| `/app/series` | 系列列表 |

## 后端 API 依赖

所有 API 走 `/api/*` 前缀，nginx 代理到 FastAPI:8000。

| 端点 | 说明 |
|------|------|
| `POST /api/login` | SPA 登录 (JSON) |
| `GET /api/home` | 首页数据 |
| `GET /api/videos` | 视频列表 |
| `GET /api/video/{vid}` | 视频详情 |
| `GET /api/albums` | 图集列表 |
| `GET /api/album/{aid}` | 图集详情 |
| `GET /api/tags` | 标签列表 |
| `GET /api/series` | 系列列表 |
| `POST /api/favorite/{hash}` | 切换收藏 |

## 注意事项

1. API 统一走 `api/index.ts`，组件不直接调 axios
2. 状态不放组件内，跨页面共享走 Pinia
3. 缩略图走 SSD WebP
4. **路由 base 是 `/app/`**，`vite.config.ts` 和 `router/index.ts` 必须一致
5. 登录状态用 `mv_authed` localStorage 标记
6. 构建: `npx vite build`（跳过 `vue-tsc`，有预存 TS 错误）
7. **`playsinline` 必须加**——缺少会导致 iOS 强制全屏和播放中断

## 自我维护

**每次改 web-vue/ 后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/web-vue-dev.md`。
