<script setup lang="ts">
import { useThemeStore } from '@/stores/theme'
import { useSettingsStore } from '@/stores/settings'
import AppTopbar from '@/components/AppTopbar.vue'
import ParticleBg from '@/components/ParticleBg.vue'

const theme = useThemeStore()
const settings = useSettingsStore()  // 强制初始化，触发 load() + applyFont()
theme.apply()
</script>

<template>
  <ParticleBg v-if="!$route.meta.noParticles" :count="$route.meta.particleCount ?? 40" />
  <AppTopbar v-if="!$route.meta.hideTopbar" />
  <router-view />
</template>
