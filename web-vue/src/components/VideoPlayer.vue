<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import Plyr from 'plyr'
import 'plyr/dist/plyr.css'

const props = defineProps<{
  src: string
  poster?: string
  autoplay?: boolean
}>()

const emit = defineEmits<{ ended: [] }>()

const videoRef = ref<HTMLVideoElement>()
let player: Plyr | null = null

onMounted(() => {
  if (!videoRef.value) return
  player = new Plyr(videoRef.value, {
    controls: ['play-large', 'play', 'progress', 'current-time', 'duration', 'mute', 'volume', 'captions', 'settings', 'pip', 'airplay', 'fullscreen'],
    settings: ['speed', 'quality'],
    speed: { selected: 1, options: [0.5, 0.75, 1, 1.25, 1.5, 2] },
    keyboard: { focused: true, global: true },
    tooltips: { controls: true, seek: true },
  })
  player.on('ended', () => emit('ended'))
})

watch(() => props.src, (newSrc) => {
  if (player && newSrc) {
    player.source = { type: 'video', sources: [{ src: newSrc }] }
    if (props.autoplay) {
      setTimeout(() => player?.play(), 300)
    }
  }
})

onUnmounted(() => {
  if (player) {
    player.destroy()
    player = null
  }
})

function enterFullscreen() {
  if (player) player.fullscreen.enter()
}

defineExpose({ enterFullscreen })
</script>

<template>
  <div class="player-wrap">
    <video ref="videoRef" :poster="poster" controls crossorigin playsinline webkit-playsinline preload="auto">
      <source :src="src" />
    </video>
  </div>
</template>

<style scoped>
.player-wrap {
  position: relative; background: #000;
  border-radius: var(--radius);
  overflow: hidden;
}
.player-wrap video { width: 100%; display: block; max-height: 70vh; }
@media (max-width: 1024px) {
  .player-wrap { border-radius: 0; }
  .player-wrap video { max-height: 50vh; }
}
</style>

<style>
/* 全屏时 — 覆盖 scoped 的 max-height，铺满屏幕 */
.plyr:fullscreen video,
.plyr:-webkit-full-screen video,
.plyr--fullscreen-active video {
  max-height: none !important;
  width: 100vw !important;
  height: 100vh !important;
  object-fit: contain !important;
}
</style>
