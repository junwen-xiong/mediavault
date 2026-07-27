# MediaVault Web 前端 (Vue3)

Vue3 + Pinia + Vite + TailwindCSS 单页应用。

## 环境要求

- Node.js ≥ 18
- npm ≥ 9

## 一键安装 & 启动

```bash
cd web-vue

# 安装依赖（仅首次，下载到 node_modules/）
npm install

# 开发模式（热更新，自动代理后端 API）
npm run dev
# → 浏览器打开 http://localhost:5173/app/

# 生产构建（输出到 dist/）
npm run build
# → dist/ 挂载到 server.py 的 /app/ 路径
```

## 目录结构

```
web-vue/
├── package.json        ← 依赖清单（相当于 requirements.txt）
├── vite.config.ts       ← Vite 构建配置 + dev proxy
├── tsconfig.json        ← TypeScript 配置
├── index.html           ← Vite 入口 HTML
├── node_modules/        ← 第三方依赖（npm install 自动生成，不入库）
├── dist/                ← 构建产物（npm run build 生成，不入库）
└── src/
    ├── main.ts           ← Vue 应用入口
    ├── App.vue           ← 根组件
    ├── style.css         ← 全局样式 + Tailwind + CSS 变量
    ├── router/index.ts   ← 路由表 + 登录守卫
    ├── api/index.ts      ← axios 封装 + 全部 API 函数
    ├── stores/           ← Pinia 状态管理
    │   ├── theme.ts      ← 皮肤/配色/背景
    │   ├── fav.ts        ← 收藏
    │   └── tags.ts       ← 标签
    ├── components/       ← 共享组件
    │   ├── AppTopbar.vue
    │   ├── ParticleBg.vue
    │   ├── TagChip.vue
    │   ├── TagEditor.vue
    │   ├── VideoPlayer.vue
    │   └── AlbumCard.vue
    └── views/            ← 页面视图
        ├── LoginView.vue
        ├── HomeView.vue
        ├── VideoListView.vue
        ├── VideoDetailView.vue
        ├── AlbumListView.vue
        ├── AlbumDetailView.vue
        ├── AlbumGalleryView.vue
        ├── SeriesListView.vue
        └── NotFoundView.vue
```
