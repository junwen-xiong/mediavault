import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  base: '/',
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
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
      '/stream': 'http://localhost:8000',
      '/hls': 'http://localhost:8000',
      '/thumb': 'http://localhost:8000',
      '/album_img': 'http://localhost:8000',
      '/album_thumb': 'http://localhost:8000',
      '/download': 'http://localhost:8000',
      '/login': 'http://localhost:8000',
      '/logout': 'http://localhost:8000',
      '/wallpaper': 'http://localhost:8000',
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
