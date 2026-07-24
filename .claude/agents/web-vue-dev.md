---
name: web-vue-dev
description: MediaVault Vue3 前端开发——Vite + Pinia + HLS，图集/视频浏览 SPA
model: sonnet
---

# MediaVault Vue3 Web 前端开发

## 项目位置

`web-vue/` — 独立的 Vue3 SPA。构建后 `dist/` 由 FastAPI 挂载到 `/app/`，nginx 代理。

## 开发流程

```bash
cd web-vue
npm run dev       # Vite 热更新 → http://localhost:5173/app/
npx vite build    # 生产构建 → dist/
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
├── router/index.ts              ← base=/app/, localStorage 登录守卫
├── api/                         ← API 层（按领域拆分）
│   ├── client.ts                ← axios 实例 + 401 拦截器
│   ├── home.ts                  ← 首页
│   ├── video.ts                 ← 视频
│   ├── album.ts                 ← 图集
│   ├── tag.ts                   ← 标签 + 收藏
│   ├── series.ts                ← 系列
│   ├── auth.ts                  ← 登录 + 统计
│   └── index.ts                 ← barrel 重导出（向后兼容）
├── composables/                 ← 组合式函数
│   └── useFormat.ts             ← 格式化（文件大小/时长/码率）
├── stores/                      ← Pinia
│   ├── theme.ts                 ← 皮肤切换
│   ├── fav.ts                   ← 收藏
│   ├── tags.ts                  ← 标签颜色表（hydrate/getColor）
│   └── settings.ts              ← 自动播放下一集等
├── components/
│   ├── AppTopbar.vue            ← 顶栏 Logo + 设置 + 登出（无导航链接）
│   ├── ParticleBg.vue           ← Canvas 粒子背景
│   ├── TagChip.vue              ← 标签芯片（全局 .tag-chip CSS）
│   ├── TagFilterButton.vue      ← 标签筛选按钮+弹窗（v-model 复用）
│   ├── VideoPlayer.vue          ← Plyr + HLS.js
│   ├── AlbumCard.vue            ← 图集卡片
│   └── SettingsModal.vue        ← 设置弹窗
└── views/
    ├── LoginView.vue
    ├── HomeView.vue
    ├── VideoListView.vue        ← 筛选栏 + 毛玻璃卡片 + 标签着色
    ├── VideoDetailView.vue      ← 播放器 + 标签编辑 + 上下文播放列表
    ├── AlbumListView.vue        ← 同上图集版
    ├── AlbumDetailView.vue      ← 大图浏览 + PhotoSwipe + 标签编辑
    ├── AlbumGalleryView.vue     ← 画廊无限滚动
    ├── SeriesListView.vue       ← 系列四宫格
    └── NotFoundView.vue
```

## 导入约定

- **新代码**: 从领域模块导入 → `import { fetchVideos } from '@/api/video'`
- **格式化**: 统一用 `@/composables/useFormat`
- **标签颜色**: 统一走 `useTagsStore().getColor(name)`，不硬编码

---

## 视觉设计规范

### 设计语言

暗色底 + Canvas 粒子 + 毛玻璃（backdrop-filter）+ 虹彩 Logo。

### Logo

- 字体：`Cinzel Decorative` 900 字重，52px
- 渐变：8色对角（白→紫→蓝→青绿→金→粉→紫→蓝→白），`background-size: 250%`
- 动画：`logoShimmer` 5s 流光，`background-position` 移动
- 发光：`drop-shadow(0 0 32px rgba(255,255,255,0.25))`
- dot：12px 白色圆点 + 双重 glow

### 场景色系

| 场景 | 主色 | 位置 |
|------|------|------|
| 视频 | `#60a5fa` 蓝 | 卡片标题/hover发光、搜索框 |
| 图集 | `#e9a040` 琥珀金 | 卡片标题/hover发光、排序下拉 |
| 标签/编辑 | `#a855f7` 紫 | 标签芯片选中、标签弹窗 |
| 筛选 | `#ff4088` 玫红 | 筛选按钮渐变、收藏按钮 |
| 系列 | 紫调 | 系列按钮/卡片 hover |

### 筛选栏控件色彩规范

```
搜索框:     蓝底 #0a1628 / 蓝边框 rgba(96,165,250,0.25) / 蓝字 #bfdbfe
下拉框:     琥珀底 #1a1008 / 琥珀边框 rgba(233,160,64,0.25) / 金字 #f0c878
标签按钮:   紫底 #1a1028 / 紫边框 rgba(168,85,247,0.25) / 紫字 #c0a8e0
筛选按钮:   玫红渐变 #ff4088 → #c82864
收藏按钮:   玫红底 #1a0810 / 玫红边框 rgba(233,69,96,0.2)
系列按钮:   紫底 / 紫边框
```

### 毛玻璃层次

```
顶栏:       blur(16px) saturate(180%), background 85%透明
筛选栏:     blur(16px) saturate(140%), background 78%透明
卡片:       blur(6px), background 82%透明
标签弹窗:   blur(24px), background rgba(10,15,26,.97)
```

### 卡片规范

```
网格:     grid auto-fill minmax(260px, 1fr), gap 16px
缩略图:   156px 固定高
背景:     半透明 + blur(6px) 毛玻璃
hover:    translateY(-4px) + 场景色 glow + 封面 scale(1.05)
动画:     cardFadeUp 逐个淡入，staggered delay
badge:    左上"视频/图集"标签 + 右上时长/张数
文件名:   13px bold，视频蓝 #93c5fd / 图集金 #f0b860
meta:     时长(clock SVG) + 文件大小
标签芯片: 每个用真实颜色(borderColor+color)，最多3个
```

### 标签交互

**全局规则**：统一的标签交互语言，整个应用一致。

- **未选中**：灰暗 `color: #4a5568`，背景几乎不可见 `rgba(255,255,255,0.02)`
- **选中**：亮色 `color: #e0c8ff`，紫色背景 `rgba(168,85,247,0.28)`，紫边框 `#c084fc`，发光 `box-shadow: 0 0 12px`
- **选中+颜色**：使用标签自身 color 属性（后端分配），加半透明背景

**组件复用**：
- `TagFilterButton` — 列表筛选 + 详情编辑用同一组件，v-model 绑定选中标签
- `TagChip` — 全局 `.tag-chip` CSS 控制样式，不在组件内重复定义

---

## 路由

| 路径 | 页面 |
|------|------|
| `/app/` | 首页 |
| `/app/login` | 登录 |
| `/app/video` | 视频列表 |
| `/app/video/{vid}` | 视频详情+播放 |
| `/app/image` | 图集列表 |
| `/app/image/{aid}` | 图集详情 |
| `/app/image/{aid}/gallery` | 画廊无限滚动 |
| `/app/series` | 系列列表 |

---

## 关键交互要求

### 播放列表上下文传递

视频详情页的播放列表必须反映进入时的筛选上下文：

- 列表→详情：`RouterLink :to="{ path, query: route.query }"` 传递所有筛选参数
- 详情 API：`load()` 传递 `search/tags/sort/fav/dur/series` → 后端构建对应播放列表
- prev/next：`router.push({ path, query: route.query })` 保持上下文
- 播放列表侧边栏：同上
- 推荐卡片：同上

**效果**：系列→系列内循环，搜索→搜索结果内循环，标签筛选→筛选结果内循环。

### HLS 视频播放

- hls.js 始终激活（`Hls.isSupported()` 即用，不检查 URL 后缀）
- 流 URL: `/stream/{vid}` → 后端返回 M3U8
- autoplay: 监听 `Hls.Events.MANIFEST_LOADED` 后再 `play()`
- 不做 `player.source = ...`（与 MSE 冲突）
- `<video playsinline preload="auto" controls crossorigin>`

### 标签编辑

详情页使用 `TagFilterButton`（与列表筛选同一组件）：
- 显示已选标签 chip 行
- 🏷 标签按钮（显示选中数） + 保存标签按钮，同一行 flex 对齐
- 点击弹出下拉框，亮=已选、灰=未选，点即切换
- 点保存标签调用 API

### 系列封面

每系列显示前4个视频/图集封面缩略图（2×2 四宫格）。
后端 `/api/series` 必须附带 `thumbs` 数组。

---

## 构建优化

`vite.config.ts` 配置 `manualChunks`：
```
hls.js      522KB  → 仅视频详情页加载
plyr        113KB  → 仅视频详情页加载
photoswipe   60KB  → 仅图集详情页加载
vue-vendor   97KB  → 全站缓存（Vue+Pinia+Router）
```

## 后端 API 依赖

| 端点 | 说明 |
|------|------|
| `POST /api/login` | SPA 登录 (JSON) |
| `GET /api/home` | 首页数据 |
| `GET /api/videos` | 视频列表（支持 search/tags/sort/fav/dur） |
| `GET /api/video/{vid}` | 视频详情（支持 series/search/tags 构建播放列表） |
| `GET /api/albums` | 图集列表 |
| `GET /api/album/{aid}` | 图集详情 |
| `GET /api/tags` | 标签列表（含 color） |
| `GET /api/series` | 系列列表（含 thumbs） |
| `POST /api/favorite/{hash}` | 切换收藏 |

## nginx

必须通过 nginx 代理（`localhost:80` → `127.0.0.1:8000`）。

关键配置：
- `proxy_buffering off` — HLS 分片流必须关闭缓冲
- `proxy_http_version 1.1` + `Connection ""` — 保持长连接
- `/hls` 路径也代理到 FastAPI

## 注意事项

1. **标签颜色走 store**：`tagsStore.hydrate(tags)` 后 `tagsStore.getColor(name)`
2. **路由 base 是 `/app/`**，`vite.config.ts` 和 `router/index.ts` 必须一致
3. **详情页 watcher**：`watch(vid/aid)` 加 `if (!newVal) return` 防卸载时无效请求
4. **共享模块**：标签/格式化/筛选条用组件复用，不在各 view 里重复
5. **旧版 CSS 是验证过的**：卡片/筛选栏/标签样式直接从旧版 `web/templates/` 移植，不改配色
6. **`playsinline` 必须加**
7. **构建**: `npx vite build`，每次改完必须构建生效

## 自我维护

**每次改 web-vue/ 后，检查本文件是否需要更新。**
