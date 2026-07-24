<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchSeriesDetail, type SeriesDetail, type SeriesDetailItem } from '@/api/series'
import VideoPlayer from '@/components/VideoPlayer.vue'

const route = useRoute()
const router = useRouter()

const name = computed(() => decodeURIComponent(route.params.name as string))
const detail = ref<SeriesDetail | null>(null)
const currentVid = ref('')
const sidebarOpen = ref(false)
let hideTimer: ReturnType<typeof setTimeout> | null = null

onMounted(async () => {
  try {
    detail.value = await fetchSeriesDetail(name.value)
    document.title = `${detail.value.name} — MediaVault`
    const firstVideo = detail.value.items.find(it => it.item_type === 'video')
    if (firstVideo) currentVid.value = firstVideo.item_id
  } catch { /* ignore */ }
})

const episodes = computed(() => detail.value?.items || [])
const currentEp = computed(() => episodes.value.find(ep => ep.item_id === currentVid.value))

function select(ep: SeriesDetailItem) {
  if (ep.item_type === 'video') {
    currentVid.value = ep.item_id
  } else {
    router.push(`/image/${ep.item_id}`)
  }
}

function onVideoEnded() {
  const idx = episodes.value.findIndex(ep => ep.item_id === currentVid.value)
  if (idx >= 0 && idx + 1 < episodes.value.length) {
    const next = episodes.value[idx + 1]
    if (next.item_type === 'video') {
      currentVid.value = next.item_id
    }
  }
}

function showSidebar() {
  if (hideTimer) { clearTimeout(hideTimer); hideTimer = null }
  sidebarOpen.value = true
}
function hideSidebar() {
  hideTimer = setTimeout(() => { sidebarOpen.value = false }, 300)
}
</script>

<template>
  <div v-if="!detail" class="loading-wrap">加载中...</div>

  <div v-else class="layout">
    <!-- 顶栏 — 透明悬浮 -->
    <div class="top-overlay">
      <a @click="router.back()" class="back-btn">← {{ detail.name }}</a>
      <span v-if="currentEp" class="ep-title">{{ currentEp.name }}</span>
      <span v-if="currentEp" class="ep-indicator">第 {{ currentEp.ep_num }} / {{ detail.total }} 集</span>
    </div>

    <!-- 播放器 — 铺满 -->
    <div v-if="currentVid" class="player-full">
      <VideoPlayer
        :src="`/stream/${currentVid}`"
        :autoplay="true"
        @ended="onVideoEnded"
      />
    </div>
    <div v-else class="no-video">本系列暂无视频</div>

    <!-- 右侧选集触发区 + 面板 -->
    <div class="sidebar-trigger" @mouseenter="showSidebar" @mouseleave="hideSidebar">
      <span class="trigger-btn" v-if="!sidebarOpen" @click="sidebarOpen = true">选集</span>
      <Transition name="slide">
        <div v-if="sidebarOpen" class="sidebar-panel" @mouseenter="showSidebar">
          <div class="sidebar-header">
            <span>选集 {{ detail.total }}</span>
            <button class="sidebar-close" @click="sidebarOpen = false">✕</button>
          </div>
          <div class="ep-grid">
            <button
              v-for="ep in episodes" :key="ep.item_id"
              :class="['ep-btn', { active: currentVid === ep.item_id }]"
              :title="ep.name"
              @click="select(ep)"
            >
              {{ ep.ep_num }}
            </button>
          </div>
        </div>
      </Transition>
    </div>
  </div>
</template>

<style scoped>
.loading-wrap { text-align: center; padding: 100px; color: var(--text-muted); }

.layout {
  position: fixed; inset: 64px 0 0 0; /* 顶栏下方全屏 */
  z-index: 1; background: #000;
}

/* 悬浮顶栏 */
.top-overlay {
  position: absolute; top: 0; left: 0; right: 0; z-index: 20;
  display: flex; align-items: center; gap: 12px;
  padding: 0 20px; height: 44px;
  background: linear-gradient(180deg, rgba(0,0,0,.7) 0%, transparent 100%);
  pointer-events: none;
}
.top-overlay > * { pointer-events: auto; }
.back-btn { color: #ccc; font-size: 13px; cursor: pointer; font-weight: 500; text-shadow: 0 1px 2px rgba(0,0,0,.5); }
.back-btn:hover { color: #fff; }
.ep-title { font-size: 13px; color: #ddd; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: center; text-shadow: 0 1px 2px rgba(0,0,0,.5); }
.ep-indicator { font-size: 12px; color: var(--accent-color, #a855f7); font-weight: 600; text-shadow: 0 1px 2px rgba(0,0,0,.5); white-space: nowrap; }

/* 播放器 */
.player-full { position: absolute; inset: 0; }
.player-full :deep(.player-wrap) { height: 100%; }
.player-full :deep(.plyr) { height: 100%; }
.player-full :deep(video) { max-height: 100vh; }
.no-video { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; color: var(--text-muted); }

/* 选集触发区 */
.sidebar-trigger {
  position: absolute; top: 0; right: 0; bottom: 0;
  width: 40px; z-index: 30;
  display: flex; align-items: center;
}
.trigger-btn {
  writing-mode: vertical-rl; letter-spacing: 4px;
  padding: 12px 6px; border-radius: 6px 0 0 6px;
  background: rgba(0,0,0,.5); color: #999;
  font-size: 12px; cursor: pointer; transition: all .2s;
  user-select: none;
}
.trigger-btn:hover { background: rgba(0,0,0,.7); color: #fff; }

/* 选集面板 */
.sidebar-panel {
  position: absolute; top: 0; right: 0; bottom: 0;
  width: 280px;
  background: rgba(10,15,26,.95);
  backdrop-filter: blur(24px) saturate(180%);
  -webkit-backdrop-filter: blur(24px) saturate(180%);
  border-left: 1px solid rgba(255,255,255,0.06);
  display: flex; flex-direction: column;
  box-shadow: -8px 0 40px rgba(0,0,0,.6);
}
.sidebar-header {
  display: flex; justify-content: space-between; align-items: center;
  padding: 16px; font-size: 14px; font-weight: 700; color: var(--text);
  border-bottom: 1px solid rgba(255,255,255,0.06); flex-shrink: 0;
}
.sidebar-close {
  background: none; border: none; color: var(--text-muted);
  font-size: 16px; cursor: pointer; padding: 2px 6px; border-radius: 4px;
}
.sidebar-close:hover { color: var(--text); background: rgba(255,255,255,0.05); }

.ep-grid {
  flex: 1; overflow-y: auto; padding: 10px;
  display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px;
  align-content: start;
}
.ep-btn {
  aspect-ratio: 1;
  display: flex; align-items: center; justify-content: center;
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.06);
  border-radius: 8px; color: var(--text-dim); font-size: 13px;
  font-weight: 600; cursor: pointer; transition: all .15s;
  font-family: var(--mv-font, inherit);
}
.ep-btn:hover { background: rgba(255,255,255,0.08); border-color: rgba(255,255,255,0.12); color: #fff; }
.ep-btn.active { background: var(--accent); color: #000; border-color: var(--accent); font-weight: 700; }

/* 滑入动效 */
.slide-enter-active { transition: all .25s cubic-bezier(.16,1,.3,1); }
.slide-leave-active { transition: all .2s ease; }
.slide-enter-from { transform: translateX(100%); }
.slide-leave-to { transform: translateX(100%); }
</style>
