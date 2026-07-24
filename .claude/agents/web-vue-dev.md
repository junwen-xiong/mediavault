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

## 目录结构（2026-07-24 分层重构）

```
web-vue/src/
├── main.ts / App.vue / style.css
├── router/index.ts              ← base=/app/, localStorage 登录守卫
├── api/                         ← API 层（按领域拆分，tree-shakable）
│   ├── client.ts                ← axios 实例 + 401 拦截器
│   ├── home.ts                  ← 首页 API + 类型
│   ├── video.ts                 ← 视频 API + 类型
│   ├── album.ts                 ← 图集 API + 类型
│   ├── tag.ts                   ← 标签 + 收藏 API
│   ├── series.ts                ← 系列 API
│   ├── auth.ts                  ← 登录 + 统计 API
│   └── index.ts                 ← barrel 重导出（向后兼容）
├── composables/                 ← 组合式函数层（跨组件共享逻辑）
│   └── useFormat.ts             ← formatFileSize/Duration/Bitrate/Meta
├── stores/                      ← Pinia: theme / fav / tags / settings
├── components/
│   ├── AppTopbar.vue            ← 顶栏 Logo+导航+皮肤+登出
│   ├── ParticleBg.vue           ← Canvas 粒子
│   ├── TagChip.vue              ← 标签芯片
│   ├── TagEditor.vue            ← 标签编辑面板
│   ├── VideoPlayer.vue          ← Plyr + HLS.js (playsinline preload=auto)
│   ├── AlbumCard.vue            ← 图集卡片
│   └── SettingsModal.vue        ← 设置弹窗
└── views/                       ← Login, Home, VideoList/Detail,
                                    AlbumList/Detail/Gallery, SeriesList, NotFound
```

### 导入约定
- **新代码**: 从领域模块导入 → `import { fetchVideos } from '@/api/video'`
- **旧代码兼容**: barrel `@/api` 仍可用，但不利于 tree-shaking
- **格式化**: 统一用 `@/composables/useFormat`，不在组件内重复定义

## 视频播放（2026-07-24 HLS）

```html
<video playsinline preload="auto" controls crossorigin>
```
- `playsinline`: iOS 内联播放不强制全屏
- `preload="auto"`: 预加载元数据
- **hls.js 始终激活**（2026-07-24 修复）：不检查 URL 后缀，`Hls.isSupported()` 就直接用。`/stream/{vid}` 端点返回 M3U8 但 URL 不以 `.m3u8` 结尾。
- 只对 `_data.fatal` 做 fallback，非致命错误（单个分片失败）交给 hls.js 内置重试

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

## 列表页返回导航丢失筛选状态 — 2026-07-24 修复

**症状**：用户搜索/筛选后进详情 → 点返回 → 筛选状态（搜索词、标签、页码）丢失。

**根因**：`syncQuery()` 在异步 API 调用之后执行（`await fetch...` 之后），如果用户在 API 返回前就导航到详情页，`syncQuery()` 不会执行，URL 永远不更新，返回后 `route.query` 是空的。

**修复**（`VideoListView.vue` + `AlbumListView.vue`）：

```javascript
async function load() {
  loading.value = true
  syncQuery()                    // ← 移到 API 调用之前，保证 URL 立即同步
  try {
    const res = await fetch(...) // ← 异步调用
    // 处理响应...
  } catch { /* ignore */ }
  finally { loading.value = false }
}
```

同时增加了 `onBeforeRouteLeave` + `sessionStorage` 兜底：
- 离开列表页去详情页时，将当前筛选状态存到 `sessionStorage`
- 重新挂载时如果 URL 没有筛选参数，从 `sessionStorage` 恢复
- 取走后立即清除，防止跨导航污染
- 仅 `to.name === 'video-detail'` 时保存（/ 视频），/ `to.name === 'album-detail'` 或 `'album-gallery'`（图集）
- URL 参数优先级高于 sessionStorage（显式导航优先）

**涉及的文件的改动**：
- `web-vue/src/views/VideoListView.vue` — syncQuery 提前 + onBeforeRouteLeave + sessionStorage
- `web-vue/src/views/AlbumListView.vue` — syncQuery 提前 + onBeforeRouteLeave + sessionStorage
