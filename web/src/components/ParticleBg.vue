<script setup lang="ts">
import { computed, onMounted, onUnmounted, watch } from 'vue'
import { tsParticles, type Container, type ISourceOptions } from '@tsparticles/engine'
import { loadSlim } from '@tsparticles/slim'
import { useThemeStore } from '@/stores/theme'

const props = withDefaults(defineProps<{ count?: number }>(), { count: 40 })
const theme = useThemeStore()

let container: Container | undefined
let disposed = false
let reloadTimer: ReturnType<typeof setTimeout> | undefined
let engineReady: Promise<void> | undefined

/** loadSlim 注册一次即可，模块级缓存 */
function ensureEngine(): Promise<void> {
  if (!engineReady) engineReady = loadSlim(tsParticles)
  return engineReady
}

// 粒子颜色：优先读 store 的独立色，auto 则用强调色
const particleColor = computed(() => {
  const custom = theme.particleColor
  if (custom && custom !== 'auto') return custom
  return theme.accent || '#a855f7'
})

function buildOptions(): ISourceOptions {
  const color = particleColor.value
  return {
    fullScreen: { enable: true, zIndex: 0 },
    fpsLimit: 60,
    detectRetina: true,
    background: { color: 'transparent' },
    particles: {
      number: {
        value: props.count,
        density: { enable: true, width: 1920, height: 1080 },
      },
      color: { value: color },
      shape: { type: 'circle' },
      size: { value: { min: 1, max: 4.5 } },
      opacity: {
        value: { min: 0.1, max: 0.55 },
        animation: { enable: true, speed: 0.7, sync: false },
      },
      links: {
        enable: true,
        distance: 130,
        color,
        opacity: 0.12,
        width: 0.5,
      },
      move: {
        enable: true,
        speed: 0.55,
        outModes: { default: 'out' },
      },
    },
    interactivity: {
      detectsOn: 'window',
      events: {
        onHover: { enable: true, mode: 'repulse' },
        resize: { enable: true },
      },
      modes: {
        repulse: { distance: 130, duration: 0.4 },
      },
    },
  }
}

async function mount() {
  await ensureEngine()
  if (disposed) return
  container?.destroy()
  container = undefined
  container = await tsParticles.load({ id: 'particles', options: buildOptions() })
  if (disposed) {
    container?.destroy()
    container = undefined
  }
}

watch([() => props.count, particleColor], () => {
  // 连续拖动数量滑块时合并重载
  if (reloadTimer) clearTimeout(reloadTimer)
  reloadTimer = setTimeout(() => {
    reloadTimer = undefined
    mount().catch(() => {})
  }, 120)
})

onMounted(() => {
  mount().catch(() => {})
})

onUnmounted(() => {
  disposed = true
  if (reloadTimer) clearTimeout(reloadTimer)
  container?.destroy()
  container = undefined
})
</script>

<template>
  <div id="particles" aria-hidden="true"></div>
</template>
