<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import Plyr from 'plyr'
import Hls from 'hls.js'
import 'plyr/dist/plyr.css'

const props = defineProps<{
  src: string
  poster?: string
  autoplay?: boolean
}>()

const emit = defineEmits<{ ended: [] }>()

const videoRef = ref<HTMLVideoElement>()
let player: Plyr | null = null
let hls: Hls | null = null

function setupHls(video: HTMLVideoElement, src: string, autoPlay: boolean = false) {
  if (hls) { hls.destroy(); hls = null }
  // Always use hls.js when supported — the /stream/{vid} endpoint returns
  // M3U8 content (Content-Type: application/vnd.apple.mpegurl) even though
  // the URL doesn't end with .m3u8. hls.js auto-detects the playlist format.
  if (Hls.isSupported()) {
    hls = new Hls()
    if (autoPlay) {
      hls.on(Hls.Events.MANIFEST_LOADED, () => {
        video.play().catch(() => {})
      })
    }
    hls.loadSource(src)
    hls.attachMedia(video)
    hls.on(Hls.Events.ERROR, (_event, _data) => {
      // If the response isn't actually HLS, fall back to native playback
      if (_data.fatal) {
        if (hls) { hls.destroy(); hls = null }
        video.src = src
      }
    })
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = src  // Safari native HLS
    if (autoPlay) video.play().catch(() => {})
  } else {
    video.src = src  // fallback: let browser try directly
    if (autoPlay) video.play().catch(() => {})
  }
}

onMounted(() => {
  if (!videoRef.value) return
  setupHls(videoRef.value, props.src, props.autoplay)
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
  if (player && newSrc && videoRef.value) {
    setupHls(videoRef.value, newSrc, props.autoplay)
  }
})

onUnmounted(() => {
  if (hls) { hls.destroy(); hls = null }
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
    <video ref="videoRef" :poster="poster" controls crossorigin="anonymous" playsinline preload="auto">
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
