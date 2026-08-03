---
name: web-vue-dev
description: MediaVault Vue3 前端开发——Vite + Pinia + HLS，图集/视频浏览 SPA
model: sonnet
---

# MediaVault Vue3 Web 前端开发

## 项目位置

`web/` — 独立的 Vue3 SPA。构建后 `web/dist/` 由 FastAPI 挂载到**根路径** `/`（`app.mount("/", StaticFiles(directory=web/dist, html=True))`，见 `components/server/app.py`），nginx 代理。

## 开发流程

```bash
cd web
npm run dev       # Vite 热更新 → http://localhost:5173/ （base=/，无 /app/ 前缀）
npx vite build    # 生产构建 → web/dist/   （跳过 vue-tsc，直接 vite build）
```

**重要**：`npm run build` 会先跑 `vue-tsc -b` 再跑 `vite build`。项目有预存的 TS 类型错误（FontSettings/ThemeSettings/VideoPlayer/fav.ts/vite.config.ts），vue-tsc 会报错并阻止 vite build 执行。**写完代码必须用 `npx vite build` 构建，不要用 `npm run build`。**

**dev 代理**（vite.config.ts → http://localhost:8000）：`/api` `/stream` `/hls` `/thumb` `/album_img` `/album_thumb` `/download` `/login` `/logout` `/wallpaper`

## 技术栈

Vue3 + TypeScript + Vite + Pinia + Vue Router + TailwindCSS 4 + Axios + Plyr + HLS.js

---

## 目录结构

```
web/src/
├── main.ts / App.vue / style.css
├── router/index.ts              ← base=/（createWebHistory('/')），localStorage mv_authed 守卫
├── api/                         ← 按领域拆分
│   ├── client.ts                ← axios 实例 + 401
│   ├── home.ts / video.ts / album.ts / tag.ts / series.ts / auth.ts
│   └── index.ts                 ← barrel 重导出
├── composables/
│   └── useFormat.ts             ← formatFileSize/Duration/Bitrate/Meta
├── stores/
│   ├── theme.ts                 ← 强调色 + 背景纹理
│   ├── settings.ts              ← 播放/字体设置
│   ├── fav.ts                   ← 收藏
│   └── tags.ts                  ← 标签颜色表 (hydrate + getColor)
├── components/
│   ├── AppTopbar.vue            ← Logo + 设置 + 登出（position:fixed，**禁 backdrop-filter**）
│   ├── ParticleBg.vue           ← Canvas 粒子
│   ├── TagChip.vue              ← 标签芯片（样式走全局 style.css）
│   ├── TagFilterButton.vue      ← 标签筛选按钮+弹窗（v-model，筛选+编辑共用）
│   ├── ColorPalette.vue         ← 设置弹窗内的色板选择器
│   ├── VideoPlayer.vue          ← Plyr + HLS.js
│   ├── VrPlayer.vue             ← Three.js VR 全景播放器
│   ├── AlbumCard.vue            ← 图集卡片（毛玻璃+动画+标签颜色）
│   └── SettingsModal.vue        ← 设置弹窗（3 tab + min-height 等高）
└── views/
    ├── LoginView / HomeView
    ├── VideoListView / VideoDetailView
    ├── AlbumListView / AlbumDetailView / AlbumGalleryView
    ├── SeriesListView / SeriesDetailView / SeriesGalleryView
    └── NotFoundView
```

## 导入约定

- 从领域模块导入：`import { fetchVideos } from '@/api/video'`
- 格式化统一走 `@/composables/useFormat`
- 标签颜色统一走 `useTagsStore().getColor(name)`，不硬编码
- 设置数据统一走对应 store，组件不自己管理持久化

---

## 核心设计规范

### 场景色系（全局不变）

| 场景 | 主色 | 位置 |
|------|------|------|
| 视频 | `#60a5fa` 蓝 | 卡片标题、hover 发光、搜索框 |
| 图集 | `#e9a040` 琥珀金 | 卡片标题、hover 发光、排序下拉 |
| 标签/编辑 | `#a855f7` 紫 | 标签选中、标签弹窗 |
| 筛选 | `#ff4088` 玫红 | 筛选按钮、收藏按钮 |
| 时长 | `#60a5fa` 蓝 | 视频详情 meta |
| 大小 | `#34d399` 绿 | 视频详情 meta |
| 日期 | `#a78bfa` 紫 | 视频详情 meta |
| 路径 | `#a78bfa` 紫 | 详情页路径文本 |
| 喜欢 | `#e94560` 红 | 收藏心形 |
| 推荐标题 | `#e9a040` 金 | 相关推荐 h4（`var(--mv-font-color, #e9a040)`） |
| 文件名字色 | `#93c5fd` 浅蓝 | 详情页文件名 |
| 返回链接 | `#60a5fa` 蓝 | 详情页返回按钮 |

### 筛选栏控件色彩

```
搜索框:     蓝底 #0a1628 / 蓝边框 rgba(96,165,250,0.25) / 蓝字 #bfdbfe
下拉框:     琥珀底 #1a1008 / 琥珀边框 rgba(233,160,64,0.25) / 金字 #f0c878
标签按钮:   紫底 #1a1028 / 紫边框 rgba(168,85,247,0.25) / 紫字 #c0a8e0
筛选按钮:   玫红渐变
收藏按钮:   玫红底 #1a0810 / 玫红边框
系列按钮:   紫底 / 紫边框
```

### 毛玻璃层次

| 层级 | blur | 背景透明度 |
|------|------|-----------|
| 顶栏 (sticky) | 12px | 92% |
| 筛选栏 | 16px saturate(140%) | 78% |
| 卡片 | 6px | 100% var(--card) |
| 标签弹窗 / 播放列表 | **无 blur**（fixed 禁 blur） | `rgba(10,15,26,.97)` 纯色 |

### 卡片规范

- 网格: `grid auto-fill minmax(260px, 1fr)` gap 16px
- 缩略图: 156px 固定高度
- 背景: `var(--card)` 纯色 + blur(6px)
- hover: translateY(-4px) + 场景色 box-shadow + 封面 scale(1.05)
- 动画: `cardFadeUp` 逐个淡入，CSS `animation-delay` 错开
- 徽章: 左上类型 + 右上时长/张数，毛玻璃底
- 文件名: 13px bold，视频蓝 `#93c5fd` / 图集金 `#f0b860`
- meta: clock SVG + 文件大小
- 标签: 每个用真实颜色 `tagsStore.getColor(t)`，inline style 写 `borderColor` + `color`

### Logo 规范

- 字体: `Cinzel Decorative` 900 字重，52px
- 渐变: 8 色对角 `linear-gradient(135deg, ...)` `background-size: 250%`
- 动画: `logoShimmer` 5s background-position 流动
- 发光: `drop-shadow(0 0 32px rgba(255,255,255,0.25))`
- dot: 12px 白色 + 双重 box-shadow

---

## 标签交互（全局统一）

**视觉规则**：未选中 = 灰暗，选中 = 亮色 + 标签自身颜色

- 全局样式在 `style.css` `.tag-chip` / `.tag-chip.active`
- 组件 `TagChip.vue` 不写重复 CSS，只保留 `.tag-x` 关闭按钮样式
- 选中时 inline style 写入标签的 `color` + `borderColor` + 半透明 `background`
- 未选中时不设 inline style，走全局灰暗 CSS

**组件复用**：
- `TagFilterButton` — 标签按钮+弹窗，`v-model` 绑定选中标签，`allTags` 传入可用标签
- 列表筛选和详情编辑用同一个 `TagFilterButton`，不再用 `TagEditor`

---

## 视频播放（HLS）

- hls.js **始终激活**（`Hls.isSupported()` 即用，不检查 URL 后缀 `.m3u8`）
- 流 URL: `/stream/{vid}` → 后端返回 M3U8
- autoplay: 监听 `Hls.Events.MANIFEST_LOADED` 再 `play()`，不用 `setTimeout`
- 不调 `player.source = ...`（与 hls.js 的 MSE 管理冲突）
- `<video playsinline preload="auto" controls crossorigin>`

## 播放列表上下文传递

视频详情页的播放列表必须反映进入时的筛选上下文：

- 列表页卡片 `:to="{ path, query: route.query }"` 传递所有筛选参数
- 详情页 `load()` 传递 `search/tags/sort/fav/dur/series` → 后端构建对应播放列表
- prev/next 导航保持 `route.query`
- **自动播下一集**（`onVideoEnded`）同样保持 `route.query`：`router.push({ path: ..., query: route.query })`，禁止裸字符串 `router.push(\`/video/...\`)`
- 播放列表侧边栏链接保持 `route.query`
- 推荐卡片跳转保持 `route.query`

---

## 各页面配色明细

### 视频列表页 (`VideoListView.vue`)

| 元素 | 颜色 | 说明 |
|------|------|------|
| 搜索框底 | `#0a1628` 70%透明 | 蓝黑底 |
| 搜索框边框 | `rgba(96,165,250,0.25)` | 蓝调 |
| 搜索框文字 | `#bfdbfe` | 浅蓝白 |
| 搜索框 focus | `#60a5fa` + glow | 蓝光 |
| 下拉框底 | `#1a1008` 70%透明 | 琥珀黑底 |
| 下拉框边框 | `rgba(233,160,64,0.25)` | 琥珀调 |
| 下拉框文字 | `#f0c878` | 浅金 |
| 标签按钮底 | `#1a1028` 70%透明 | 紫黑底 |
| 标签按钮边框 | `rgba(168,85,247,0.25)` | 紫调 |
| 标签按钮文字 | `#c0a8e0` | 淡紫 |
| 筛选按钮 | 玫红渐变 `#ff4088`→`#c82864` | |
| 收藏按钮底 | `#1a0810` 60%透明 | 玫红黑底 |
| 收藏按钮边框 | `rgba(233,69,96,0.2)` | |
| 收藏激活 | `rgba(233,69,96,0.18)` + 红发光 | |
| 系列按钮 | `#1a1028` 60% + 紫边框 | |
| 卡片底 | `var(--card)` 纯色 | |
| 卡片 hover | `--blue` 边框 + `rgba(96,165,250,0.12)` 蓝发光 | |
| 卡片标题 | `#93c5fd` hover→`#bfdbfe` | |
| 卡片时长 | `#93c5fd` | badge 蓝字 |
| 卡片文件大小 | `#b0c8e0` | meta val |
| 卡片标签 | 标签自身 color (inline) | 有颜色就用 |

### 图集列表页 (`AlbumListView.vue`)

同视频列表，差异：卡片 hover 琥珀 `--amber` + `rgba(233,160,64,0.12)`，排序下拉+卡片标题琥珀系。

### 视频详情页 (`VideoDetailView.vue`)

| 元素 | 颜色 |
|------|------|
| 返回按钮 | `#60a5fa` |
| 文件名 | `#93c5fd` bold |
| 位置指示 | `#60a5fa` |
| nav 按钮 | `#93c5fd` hover→`#bfdbfe` |
| 收藏心形 | `#e94560` 红 |
| 标签芯片行 | 标签自身色 (active) |
| 标签行底 | `var(--card)` |
| 保存标签按钮 | 紫色渐变 `#a855f7`→`#7c3aed` |
| 播放列表面板 | `rgba(10,15,26,.97)` 纯色（fixed，禁 blur） |
| meta 时长 | `#60a5fa` 蓝 |
| meta 编码 | `#e9a040` 金 |
| meta 分辨率 | `#a78bfa` 紫 |
| meta 大小 | `#34d399` 绿 |
| meta 码率 | `#34d399` 绿 |
| meta 日期 | `#a78bfa` 紫 |
| 文件路径 | `#a78bfa` 紫 |
| 推荐标题 | `var(--mv-font-color, #e9a040)` 金 bold |
| 推荐卡片 hover | `--blue` 蓝边框 |

### 图集详情页 (`AlbumDetailView.vue`)

| 元素 | 颜色 |
|------|------|
| 返回按钮 | `#f0b860` 琥珀 |
| 图集名 | `#f0c878` 金 |
| 张数 | `#a08050` |
| nav 按钮 | 琥珀边框+文字 |
| 画廊按钮 | `rgba(233,160,64,0.2)` 琥珀底 |
| 缩略图条 | 琥珀边框+发光（active） |
| meta 文件大小 | `#34d399` 绿 |
| meta 数量 | `#60a5fa` 蓝 |
| meta 路径 | `#a78bfa` 紫 |
| 推荐标题 | `var(--mv-font-color, #e9a040)` 金（与视频版一致） |

### 系列列表页 (`SeriesListView.vue`)

| 元素 | 颜色 |
|------|------|
| tab 按钮 | `var(--card)` → active `rgba(168,85,247,0.15)` |
| 卡片 hover | 紫边框 `#a855f7` + 紫发光 |
| 缩略图区 | `#0a0f1a` 深色底 |

### 顶栏 (`AppTopbar.vue`)

| 元素 | 颜色 |
|------|------|
| Logo | 8 色渐变 `background-clip: text`，52px，Cinzel Decorative 900 |
| Logo 发光 | `drop-shadow(0 0 32px rgba(255,255,255,0.25))` |
| dot | 白色 12px + `0 0 16px rgba(255,255,255,0.7)` |
| 设置/登出按钮 | `var(--text-dim)` → hover white |
| 底 | `rgba(11,17,32,.92)` 纯色（fixed，禁 blur） |

### 设置弹窗 (`SettingsModal.vue`)

| 元素 | 颜色 |
|------|------|
| 底 | `var(--surface)` |
| tab active | `var(--accent-color)` 下划线+文字 |
| chip active | `var(--accent)` 背景 + `#000` 文字 |
| swatch active | 白边框 + `var(--accent-color)` box-shadow |
| toggle on | `var(--accent)` 背景 |
| 应用按钮 | inline `theme.accent` 背景 |
| 滑块 | `accent-color: var(--accent)` |

### 标签弹窗 (`TagFilterButton.vue`)

| 元素 | 颜色 |
|------|------|
| 弹窗底 | `rgba(10,15,26,.97)` 纯色（fixed，禁 blur） |
| 弹窗边框 | `rgba(168,85,247,0.2)` |
| 搜索框底 | `#1a1028` 60%透明 |
| 搜索框 focus | `#a855f7` + 紫发光 |
| TagChip 未选 | `#4a5568` 字 + 几乎不可见背景 |
| TagChip 选中 | `#e0c8ff` 字 + `rgba(168,85,247,0.28)` 底 + `#c084fc` 边框 + 紫发光 |

---

## 关键 Bug 记录

### `backdrop-filter` + `position: fixed` 导致固定定位失效

**症状**：`position: fixed` 元素不生效，跟随页面滚动。

**排查过程**：
1. 怀疑 `overflow-x: hidden` 破坏 sticky → 去掉无效
2. 改成 `position: sticky` 无效
3. 改成 `position: fixed !important` 无效
4. 怀疑粒子 Canvas 干扰 → 关掉粒子无效
5. 怀疑浏览器缓存 → 换 Edge 清缓存无效
6. 去掉 `backdrop-filter` → **立刻修复**

**根因**：`backdrop-filter: blur()` 在 `position: fixed` 元素上会创建新的渲染层，导致 fixed 定位相对于该层而非视口。

**规则**：
- `position: fixed` 元素：**禁止** `backdrop-filter`，用半透明纯色替代（如 `rgba(10,15,26,.97)` / `rgba(11,17,32,.92)`）
- 正常文档流 / sticky 元素：可以安全使用 `backdrop-filter`

**影响文件（已修复）**：
- `AppTopbar.vue` — 去 blur，改 `rgba(11,17,32,.92)`（2026-08-03）
- `VideoDetailView.vue` `.playlist-panel` — 去 blur(16px)，保留 `rgba(10,15,26,.97)`（2026-08-04）
- `TagFilterButton.vue` `.tag-popup` — 去 blur(24px)，保留 `rgba(10,15,26,.97)`（2026-08-04）

### 自动播下一集丢失筛选上下文

**症状**：`onVideoEnded` 里 `router.push(\`/video/${next_vid}\`)` 裸字符串，不传 `route.query`，导致自动连播时播放列表/prev/next 上下文丢失。

**修复**（2026-08-04）：改 `router.push({ path: ..., query: route.query })`，与 `goPrev`/`goNext`、播放列表侧边栏、推荐卡片一致。

### 图集详情推荐标题色偏离

**症状**：`AlbumDetailView.vue` `.rec-group h4 { color: var(--text-dim) }`，而定义要求金色 `#e9a040`（视频版正确用了 `var(--mv-font-color, #e9a040)`）。

**修复**（2026-08-04）：改 `color: var(--mv-font-color, #e9a040)`，与视频版一致。

---

## 强调色/皮肤系统

### 架构

- **设置面板**：右侧滑出，毛玻璃底，无遮罩（原页面可操作）
- **注册表机制**：`components/settings/` 下每个设置独立组件，`SettingsModal` 的 `registry[]` 注册一行即加入菜单
- **新增设置步骤**：1) 建 `components/settings/XxxSettings.vue`  2) `registry` 加一行 `{ key, label, icon, comp }`
- **背景色**（24 色板 + 取色器）：控制页面底色 + UI 高亮（`--accent` / `--bg` / `--surface`）
- **卡片颜色**（独立色板 + 取色器 + 亮度 20%~70%）：独立于背景色，控制 `--card`
- **背景纹理**（纯色/渐变/网点/网格）
- **字体**：5 款字体 + 字号 12-20px + 7 色（`--mv-font` / `--mv-font-size` / `--mv-font-color`）
- **播放**：自动播放下一集开关

### 踩过的坑

1. **强调色 vs 配色方案**：最初设计了 8 套配色方案 + 独立强调色选项，用户困惑。最终简化为：暗底不变 + 只选强调色。
2. **渐变 accent**：CSS 渐变字符串设到 `--accent`，用 `var(--accent)` 在 `color`/`border-color` 上不生效（只认 background）。尝试过双变量（`--accent` + `--accent-color`）、注入 `<style>` 标签、DOM querySelector 写 style，均因 Vue scoped CSS 优先级和时机问题失败。最终删掉渐变方案。
3. **背景染色 visibility**：JS `color-mix()` CSS 函数有浏览器兼容问题；JS 手动 `mixColor` 虽能用但混出来的颜色用户不满意。根源：强调色混黑色做底，本质上是"买家秀 vs 卖家秀"——选色器里小色块 vs 全屏大面积，视觉差异巨大。其他 App 用的是动画粒子/光晕而非改背景色。

---

## 路由

`createWebHistory('/')`，base=**/**（无 `/app/` 前缀）。守卫：`localStorage['mv_authed'] === '1'`，未登录跳 `/login`。

| 路径 | 页面 |
|------|------|
| `/` | 首页 |
| `/login` | 登录 |
| `/video` | 视频列表 |
| `/video/{vid}` | 视频详情+播放 |
| `/image` | 图集列表 |
| `/image/{aid}` | 图集详情 |
| `/image/{aid}/gallery` | 画廊 |
| `/series` | 系列列表 |
| `/series/{name}` | 系列详情 |
| `/:pathMatch(.*)*` | 404 |

---

## VR 全景播放

### 标签驱动

用户给视频打上 `VR` 标签即可触发全景播放器。辅助标签：`360°`（全景点，默认 180°）、`3D-SBS`（左右 3D）、`3D-OU`（上下 3D）、`空间视频`。

### 架构

```
VideoDetailView.vue
  ├── tags 不含 "VR" → VideoPlayer.vue（Plyr + hls.js，一切不变）
  └── tags 含 "VR"   → VrPlayer.vue
                          ├── 隐藏 <video> + hls.js（复用现有流 /stream/{vid}）
                          ├── Three.js 球体纹理渲染（side: BackSide）
                          ├── OrbitControls（鼠标拖拽 + 触摸 + 滚轮缩放）
                          ├── WebXR 按钮 → PICO 浏览器一键沉浸
                          └── expose enterFullscreen()
```

### 筛选栏 VR 按钮

`VideoListView.vue` 筛选栏新增 🔮 VR 按钮，颜色 `#c084fc`。`vrOnly` 是 computed（`selectedTags.includes('VR')`），与标签面板自然同步。

### 视频详情页 VR 检测

```typescript
const isVR = computed(() => tags.value.includes('VR'))
const vrIs360 = computed(() => tags.value.includes('360°'))
const vrIsSBS = computed(() => tags.value.includes('3D-SBS'))
const vrIsOU = computed(() => tags.value.includes('3D-OU'))
```

## 构建优化

`vite.config.ts` manualChunks（base=`/`，target es2020）:
- `hls` 522KB → 仅视频详情加载
- `plyr` 113KB → 仅视频详情加载
- `photoswipe` 60KB → 仅图集详情加载
- `three` 506KB → 仅 VR 视频详情加载
- `vue-vendor` 107KB → 全站缓存

## 后端 API 依赖

| 端点 | 说明 |
|------|------|
| `GET /api/videos` | 视频列表（search/tags/sort/fav/dur） |
| `GET /api/video/{vid}` | 视频详情（series/search/tags 构建播放列表） |
| `GET /api/albums` | 图集列表 |
| `GET /api/album/{aid}` | 图集详情 |
| `GET /api/tags` | 标签列表（含 color） |
| `GET /api/series` | 系列列表（需含 thumbs） |
| `POST /api/login` | SPA 登录 |
| `POST /api/favorite/{hash}` | 收藏切换 |

## nginx

必须通过 nginx 代理（:80 → :8000）。关键：`proxy_buffering off`、`proxy_http_version 1.1`、`/hls` 路径。桌面端启动器设置 `MV_NGINX=1` 时启用 X-Accel sendfile（`/protected/C:/` 盘符前缀匹配）；开发直跑 uvicorn 不设 → FileResponse。

## 注意事项

1. 标签颜色走 `tagsStore.hydrate(tags)` → `tagsStore.getColor(name)`
2. **每次改完必须 `cd web && npx vite build`**，构建到 `web/dist/`（跳过 vue-tsc，直接用 vite）
3. 改后端 `.py` 文件必须重启 FastAPI
4. 详情页 `watch(vid/aid)` 必须加 `if (!newVal) return`
5. 旧版 CSS（`web/templates/`）是验证过的配色，不要随意改色值
6. 新组件优先复用，同功能不同页面用同一组件
7. 构建跳过 `vue-tsc`（有预存 TS 错误）
8. **`position: fixed` 元素禁止 `backdrop-filter`**（见关键 Bug 记录），用半透明纯色替代

## 自我维护

每次改 `web/` 后检查本文件是否需要更新。
