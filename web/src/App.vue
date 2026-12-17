<script setup lang="ts">
import { useThemeStore } from '@/stores/theme'
import { useWallpaperStore } from '@/stores/wallpaper'
import { useSettingsStore } from '@/stores/settings'
import AppTopbar from '@/components/AppTopbar.vue'
import ParticleBg from '@/components/ParticleBg.vue'

const theme = useThemeStore()
const settings = useSettingsStore()  // 强制初始化，触发 load() + applyFont()
const wallpaper = useWallpaperStore()
theme.apply()
// 恢复上次壁纸（服务端 /api/wallpaper 优先，失败回退 localStorage）
wallpaper.restore().catch(() => {})
</script>

<template>
  <ParticleBg v-if="!$route.meta.noParticles && theme.particleCount > 0" :count="theme.particleCount" />
  <AppTopbar v-if="!$route.meta.hideTopbar" />
  <router-view />
</template>
