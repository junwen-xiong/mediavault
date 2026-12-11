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
// 播放失败时给用户一个可见的出口：以前 hls.js fatal 直接 destroy 后把 m3u8 当视频播，
// 结果就是一块纯黑屏，既没提示也没法重试。
const errMsg = ref('')
let netRetries = 0
const MAX_NET_RETRIES = 3

function setupHls(video: HTMLVideoElement, src: string, autoPlay: boolean = false) {
  if (hls) { hls.destroy(); hls = null }
  errMsg.value = ''
  netRetries = 0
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
    hls.on(Hls.Events.ERROR, (_event, data) => {
      if (!data.fatal || !hls) return
      if (data.type === Hls.ErrorTypes.NETWORK_ERROR && netRetries < MAX_NET_RETRIES) {
        // 服务端可能正在后台切 HLS（首请求只负责触发），重试几次通常就好了
        netRetries += 1
        setTimeout(() => hls?.startLoad(), 1000 * netRetries)
        return
      }
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && netRetries < MAX_NET_RETRIES) {
        netRetries += 1
        hls.recoverMediaError()
        return
      }
      hls.destroy()
      hls = null
      errMsg.value = data.type === Hls.ErrorTypes.NETWORK_ERROR
        ? '视频加载失败（网络或转码中），请稍后重试'
        : '视频编码不受支持或文件损坏'
    })
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = src  // Safari native HLS
    if (autoPlay) video.play().catch(() => {})
  } else {
    video.src = src  // fallback: let browser try directly
    if (autoPlay) video.play().catch(() => {})
  }
}

function reload() {
  if (!videoRef.value || !props.src) return
  setupHls(videoRef.value, props.src, props.autoplay)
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
    <!-- 不再放 <source>：hls.js 通过 MSE 接管同一个 video，静态 source 会让浏览器先自己试播一遍 -->
    <video ref="videoRef" :poster="poster" controls crossorigin="anonymous" playsinline preload="auto"></video>
    <div v-if="errMsg" class="player-err">
      <p>{{ errMsg }}</p>
      <button @click="reload">重试</button>
    </div>
  </div>
</template>

<style scoped>
.player-wrap {
  position: relative; background: #000;
  border-radius: var(--radius);
  overflow: hidden;
}
.player-wrap video { width: 100%; display: block; max-height: 70vh; }
.player-err {
  position: absolute; inset: 0; display: flex; flex-direction: column;
  align-items: center; justify-content: center; gap: 12px;
  background: rgba(2, 5, 16, .82); color: var(--text-dim); font-size: 13px;
}
.player-err button {
  background: rgba(96, 165, 250, .18); border: 1px solid rgba(96, 165, 250, .45);
  color: #93c5fd; padding: 6px 18px; border-radius: 6px; cursor: pointer;
}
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
