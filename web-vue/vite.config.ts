import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  base: '/app/',
  plugins: [vue(), tailwindcss()],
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
