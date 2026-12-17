<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchSeriesDetail, type SeriesDetail, type SeriesDetailItem } from '@/api/series'
import { MV_BASE } from '@/api/client'
import VideoPlayer from '@/components/VideoPlayer.vue'

const route = useRoute()
const router = useRouter()

const name = computed(() => decodeURIComponent(route.params.name as string))
const detail = ref<SeriesDetail | null>(null)
const allDetail = ref<SeriesDetail | null>(null)  // 全量数据（用于计数）
const currentId = ref('')  // 当前选中项（视频/图集通用）
const sidebarOpen = ref(false)
const tab = ref<'all' | 'video' | 'image'>('all')
const loading = ref(false)
let hideTimer: ReturnType<typeof setTimeout> | null = null

async function load(type?: string) {
  loading.value = true
  try {
    detail.value = await fetchSeriesDetail(name.value, type)
    document.title = `${detail.value.name} — MediaVault`
    if (!type) {
      allDetail.value = detail.value
    }
    // 默认选中第一项；若为图集则直接跳系列画廊
    const items = detail.value?.items || []
    if (items.length && !currentId.value) {
      const first = items[0]
      if (first.item_type === 'image') {
        router.replace({ path: `/image/${first.item_id}/gallery`, query: { series: name.value } })
        return
      }
      currentId.value = first.item_id
    }
  } catch { /* ignore */ }
  finally { loading.value = false }
}

onMounted(() => load())

watch(tab, (t) => {
  currentId.value = ''  // 切 tab 时重置
  load(t === 'all' ? undefined : t)
})

const episodes = computed(() => detail.value?.items || [])
const videoCount = computed(() => (allDetail.value?.items || []).filter(it => it.item_type === 'video').length)
const imageCount = computed(() => (allDetail.value?.items || []).filter(it => it.item_type === 'image').length)
const currentEp = computed(() => episodes.value.find(ep => ep.item_id === currentId.value))
const isVideo = computed(() => currentEp.value?.item_type === 'video')

function select(ep: SeriesDetailItem) {
  if (ep.item_type === 'image') {
    router.push({ path: `/image/${ep.item_id}/gallery`, query: { series: name.value } })
  } else {
    currentId.value = ep.item_id
  }
}

function onVideoEnded() {
  const idx = episodes.value.findIndex(ep => ep.item_id === currentId.value)
  if (idx >= 0 && idx + 1 < episodes.value.length) {
    const next = episodes.value[idx + 1]
    if (next.item_type === 'video') {
      currentId.value = next.item_id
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
      <span v-if="currentEp" class="ep-indicator">第 {{ currentEp.ep_num }} / {{ episodes.length }} 集</span>
    </div>

    <!-- 主区域 — 视频播放器 / 图集预览 -->
    <div v-if="currentId && isVideo" class="player-full">
      <VideoPlayer
        :src="`${MV_BASE}/stream/${currentId}`"
        :autoplay="true"
        @ended="onVideoEnded"
      />
    </div>
    <div v-else-if="currentId && !isVideo" class="image-preview">
      <img :src="currentEp?.thumb || ''" :alt="currentEp?.name" />
      <a
        :href="`${MV_BASE}/image/${currentId}/gallery`"
        class="gallery-link"
        @click.prevent="router.push(`/image/${currentId}/gallery`)"
      >进入画廊 →</a>
    </div>
    <div v-else class="no-video">暂无内容</div>

    <!-- 右侧选集触发区 + 面板 -->
    <div class="sidebar-trigger" @mouseenter="showSidebar" @mouseleave="hideSidebar">
      <span class="trigger-btn" v-if="!sidebarOpen" @click="sidebarOpen = true">选集</span>
      <Transition name="slide">
        <div v-if="sidebarOpen" class="sidebar-panel" @mouseenter="showSidebar">
          <div class="sidebar-header">
            <span>选集 {{ episodes.length }}</span>
            <button class="sidebar-close" @click="sidebarOpen = false">✕</button>
          </div>
          <!-- 类型筛选 tabs -->
          <div class="sidebar-tabs">
            <button :class="{ active: tab === 'all' }" @click="tab = 'all'">全部 {{ allDetail?.total || detail.total }}</button>
            <button :class="{ active: tab === 'video' }" @click="tab = 'video'" v-if="videoCount">▶ 视频 {{ videoCount }}</button>
            <button :class="{ active: tab === 'image' }" @click="tab = 'image'" v-if="imageCount">▣ 图集 {{ imageCount }}</button>
          </div>
          <div class="ep-grid">
            <button
              v-for="ep in episodes" :key="ep.item_id"
              :class="['ep-btn', { active: currentId === ep.item_id, 'is-image': ep.item_type === 'image' }]"
              :title="ep.name"
              @click="select(ep)"
            >
              <span class="ep-type-badge">{{ ep.item_type === 'video' ? '▶' : '▣' }}</span>
              <span class="ep-num">{{ ep.ep_num }}</span>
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

/* 图集预览 */
.image-preview {
  position: absolute; inset: 0;
  display: flex; align-items: center; justify-content: center;
  background: #000;
}
.image-preview img {
  max-width: 100%; max-height: calc(100vh - 64px); object-fit: contain;
}
.gallery-link {
  position: absolute; bottom: 20px; right: 20px;
  background: rgba(233,160,64,0.2); color: #f0b860;
  border: 1px solid rgba(233,160,64,0.4);
  padding: 8px 18px; border-radius: 8px; font-size: 14px;
  font-weight: 600; text-decoration: none; cursor: pointer;
  transition: all .2s; z-index: 10;
}
.gallery-link:hover { background: rgba(233,160,64,0.35); color: #fff; }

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

/* 类型 tabs */
.sidebar-tabs {
  display: flex; gap: 4px; padding: 10px; border-bottom: 1px solid rgba(255,255,255,0.04);
  flex-shrink: 0;
}
.sidebar-tabs button {
  flex: 1; padding: 5px 0; border-radius: 6px; border: 1px solid transparent;
  background: transparent; color: var(--text-muted); font-size: 11px;
  font-weight: 600; cursor: pointer; transition: all .15s;
  font-family: var(--mv-font, inherit);
}
.sidebar-tabs button:hover { color: var(--text); background: rgba(255,255,255,0.04); }
.sidebar-tabs button.active {
  background: rgba(168,85,247,0.15); color: #c084fc; border-color: rgba(168,85,247,0.3);
}

.ep-grid {
  flex: 1; overflow-y: auto; padding: 10px;
  display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px;
  align-content: start;
}
.ep-btn {
  aspect-ratio: 1;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px;
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.06);
  border-radius: 8px; color: var(--text-dim); font-size: 13px;
  font-weight: 600; cursor: pointer; transition: all .15s;
  font-family: var(--mv-font, inherit);
}
.ep-btn:hover { background: rgba(255,255,255,0.08); border-color: rgba(255,255,255,0.12); color: #fff; }
.ep-btn.active { background: var(--accent); color: #000; border-color: var(--accent); font-weight: 700; }
.ep-btn.is-image { border-color: rgba(233,160,64,0.2); }
.ep-btn.is-image:hover { border-color: rgba(233,160,64,0.4); }
.ep-type-badge { font-size: 8px; opacity: .5; line-height: 1; }
.ep-btn.active .ep-type-badge { opacity: .7; }
.ep-num { font-size: 12px; line-height: 1; }

/* 滑入动效 */
.slide-enter-active { transition: all .25s cubic-bezier(.16,1,.3,1); }
.slide-leave-active { transition: all .2s ease; }
.slide-enter-from { transform: translateX(100%); }
.slide-leave-to { transform: translateX(100%); }
</style>
