import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { fileURLToPath, URL } from 'node:url'

// 跨工程公用的 UI 基座（web-server/components/ui-foundation）
const sharedUi = fileURLToPath(new URL('../../../components/ui-foundation', import.meta.url))
// 跨工程自研公共组件库：web-server/components/self（直接引用，不复制）
const selfPkg = fileURLToPath(new URL('../../../components/self', import.meta.url))
// 共享平台前端组件：web-server/components/platform/web（壁纸组件 wallpaper_engine）
const platformWeb = fileURLToPath(new URL('../../../components/platform/web', import.meta.url))
const webRoot = fileURLToPath(new URL('.', import.meta.url))

export default defineConfig({
  base: '/mediavault/',
  plugins: [
    vue(),
    tailwindcss(),
    // Element Plus 按需引入：组件 + ElMessage/ElMessageBox 等命令式 API
    AutoImport({
      resolvers: [ElementPlusResolver()],
      dts: 'src/types/auto-imports.d.ts',
    }),
    Components({
      resolvers: [ElementPlusResolver()],
      dts: 'src/types/components.d.ts',
    }),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      '@ui': sharedUi,
      '@self': selfPkg,
      '@platform': platformWeb,
    },
  },
  server: {
    // @ui / @self / @platform 指向 web/ 之外的共享目录，dev server 需要显式放行
    fs: { allow: [webRoot, sharedUi, selfPkg, platformWeb] },
    port: 5173,
    // 控制台网关把本服务挂在 /mediavault 下；dev 也按同一路径代理，避免两套地址
    proxy: {
      '/mediavault': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (p: string) => p.replace(/^\/mediavault/, ''),
      },
    },
  },
  build: {
    target: 'es2020',
    cssMinify: true,
    rollupOptions: {
      output: {
        // 只给体量最大的几个库手动分组；Element Plus 交给 Vite 自动按页共享，
        // 否则强制成组会把整包拉进来（实测 924 kB）
        manualChunks: {
          'hls': ['hls.js'],
          'plyr': ['plyr'],
          'photoswipe': ['photoswipe'],
          'three': ['three'],
          'vue-vendor': ['vue', 'vue-router', 'pinia'],
        },
      },
    },
  },
})
