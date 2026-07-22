---
name: web-vue-dev
description: MediaVault Vue3 前端开发——Vite + Pinia + TailwindCSS，图集/视频浏览 SPA
model: sonnet
---

# MediaVault Vue3 Web 前端开发

## 项目位置

`web-vue/` — 独立的 Vue3 SPA 项目，与旧版 Jinja2（`web/`）共存。

## 开发流程

```bash
# 首次
cd web-vue
npm install        # 安装依赖（或双击 setup.bat）

# 日常开发
npm run dev        # 启动 Vite 热更新服务器 → http://localhost:5173/app/

# 发布
npm run build      # 构建 → dist/，server.py 自动挂载到 /app/
```

开发时 Vite 自动代理 `/api`、`/stream` 等请求到 `http://localhost:8000`（后端 server.py 需要同时运行）。

## 技术栈

```
Vue3 + TypeScript + Vite
Pinia（状态管理）
Vue Router（客户端路由，history mode，base=/app/）
TailwindCSS 4（通过 @tailwindcss/vite 插件）
Axios（API 请求）
Plyr（视频播放器）
```

## 目录结构

```
web-vue/
├── setup.bat            ← 一键安装启动
├── package.json         ← 依赖清单
├── vite.config.ts       ← Vite 配置 + dev proxy
├── index.html           ← 入口 HTML
├── src/
│   ├── main.ts           ← createApp + Pinia + Router
│   ├── App.vue           ← 根组件（粒子背景 + 顶栏 + router-view）
│   ├── style.css         ← Tailwind + CSS 变量（主题色/毛玻璃/动画）
│   ├── router/index.ts   ← 路由表 + localStorage 登录守卫
│   ├── api/index.ts      ← axios 封装 + 全部 API 类型 & 函数
│   ├── stores/           ← Pinia stores
│   │   ├── theme.ts      ← 皮肤/配色/24色调色板/背景纹理
│   │   ├── fav.ts        ← 收藏状态
│   │   └── tags.ts       ← 标签缓存
│   ├── components/       ← 共享组件
│   │   ├── AppTopbar.vue     ← 顶栏（Logo+导航+皮肤弹窗+登出）
│   │   ├── ParticleBg.vue    ← Canvas 粒子动画
│   │   ├── TagChip.vue       ← 标签芯片
│   │   ├── TagEditor.vue     ← 标签编辑面板（搜索+切换+新增）
│   │   ├── VideoPlayer.vue   ← Plyr 播放器封装
│   │   └── AlbumCard.vue     ← 图集卡片
│   └── views/            ← 页面
│       ├── LoginView.vue        ← 登录页
│       ├── HomeView.vue         ← 首页（入口卡+最近+统计）
│       ├── VideoListView.vue    ← 视频列表（筛选+排序+分页）
│       ├── VideoDetailView.vue  ← 视频详情（播放器+列表+推荐）
│       ├── AlbumListView.vue    ← 图集列表
│       ├── AlbumDetailView.vue  ← 图集详情（图片浏览器+缩略图条）
│       ├── AlbumGalleryView.vue ← 图集画廊（无限滚动+自动播放）
│       ├── SeriesListView.vue   ← 系列列表
│       └── NotFoundView.vue     ← 404
```

## 设计系统

每个页面/组件独立 `<style scoped>`，全局变量在 `style.css` 中定义。

### CSS 变量（可通过皮肤弹窗切换）
```css
--bg, --surface, --card          /* 背景层级 */
--border, --border-hover          /* 边框 */
--text, --text-dim, --text-muted  /* 文字层级 */
--green, --amber, --red, --blue   /* 场景色 */
--accent                          /* 强调色 */
```

### 场景色系
| 场景 | 主色 | 使用位置 |
|------|------|----------|
| 视频 | #60a5fa 蓝 | 入口卡、视频卡、筛选框 |
| 图集 | #e9a040 琥珀 | 入口卡、图集卡、排序下拉 |
| 标签 | #a855f7 紫 | 标签弹窗、编辑面板 |
| 筛选 | #ff4088 玫红 | 筛选按钮、分页 |

### 视觉特效
- **虹彩 Logo**: Cinzel Decorative 字体，8 色对角渐变 5s 流动
- **粒子**: Canvas 动画，径向渐变光晕 + 核心 + 连线 + 鼠标排斥
- **毛玻璃**: `backdrop-filter: blur()` + 半透明背景
- **环境光晕**: 大 orb（`filter: blur(120px)`）+ 呼吸动画（首页）

## 后端 API 依赖

前端调用 `server.py` 中的 JSON API（全部 `/api/*` 前缀）：

| 端点 | 说明 |
|------|------|
| `POST /api/login` | SPA 登录（JSON） |
| `GET /api/home` | 首页数据 |
| `GET /api/videos` | 视频列表（分页+筛选+排序） |
| `GET /api/video/{vid}` | 视频详情+播放列表+推荐 |
| `GET /api/albums` | 图集列表 |
| `GET /api/album/{aid}` | 图集详情+推荐 |
| `GET /api/album/{aid}/images` | 图集内图片列表 |
| `GET /api/tags` | 全量标签 |
| `GET /api/tags/search?q=` | 标签搜索 |
| `GET /api/series` | 系列列表 |
| `GET /api/series/{name}` | 系列详情 |
| `POST /api/video/{vid}/retag` | 视频改标签 |
| `POST /api/album/{aid}/retag` | 图集改标签 |
| `POST /api/favorite/{hash}` | 切换收藏 |
| `GET /api/stats` | 统计 |

## 新旧共存

| | 旧版 Jinja2 | 新版 Vue3 |
|---|---|---|
| 路径 | `http://localhost:8000/` | `http://localhost:8000/app/` |
| 代码 | `web/` | `web-vue/` |
| 渲染 | 服务端 Jinja2 | 客户端 Vue SFC |
| 构建 | 无 | `npm run build` → `dist/` |

## 注意事项

1. **优先使用现成模块，少自己写** — Plyr 做播放器、PhotoSwipe 做图集灯箱、浏览器原生 Fullscreen API 做全屏。不要自己造轮子
2. **路由 base 是 `/app/`** — `vite.config.ts` 的 `base` 和 `router/index.ts` 的 `createWebHistory('/app/')` 必须一致
3. **登录状态用 localStorage** — `mv_token` cookie 是 httponly，JS 读不到，改用 `mv_authed` 标记
4. **API 统一走 `api/index.ts`** — 组件不直接调 axios
5. **跨页面状态走 Pinia** — fav/tags/theme 三个 store
6. **缩略图走 SSD** — `album_img?full=thumb` 或 `ImageFile.thumb_path`
7. **构建后 server.py 自动挂载** — `dist/` 目录存在即挂载到 `/app`
8. **开发时需同时运行 server.py** — Vite dev server 只做前端热更新，API 走 proxy 到 8000
