<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchVideoDetail, retagVideo, type VideoDetail } from '@/api/video'
import { MV_BASE } from '@/api/client'
import { useFavStore } from '@/stores/fav'
import { useSettingsStore } from '@/stores/settings'
import VideoPlayer from '@/components/VideoPlayer.vue'
import VrPlayer from '@/components/VrPlayer.vue'
import TagFilterButton from '@/components/TagFilterButton.vue'
import TagChip from '@/components/TagChip.vue'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useTagsStore } from '@/stores/tags'
import { formatMeta } from '@/composables/useFormat'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()

const vid = computed(() => route.params.vid as string)
const video = ref<VideoDetail | null>(null)
const showPlaylist = ref(false)
const tags = ref<string[]>([])
const tagSaving = ref(false)
const playerRef = ref<{ enterFullscreen: () => void }>()
const isVR = computed(() => tags.value.includes('VR'))
const vrIs360 = computed(() => tags.value.includes('360°'))
const vrIsSBS = computed(() => tags.value.includes('3D-SBS'))
const vrIsOU = computed(() => tags.value.includes('3D-OU'))
const settings = useSettingsStore()
const tagsStore = useTagsStore()
const allTags = ref<TagInfo[]>([])
const autoplay = ref(false)

async function load() {
  try {
    const params: Record<string, string> = {}
    // 传递所有筛选上下文 → 后端据此构建播放列表
    if (route.query.series) params.series = String(route.query.series)
    if (route.query.search) params.search = String(route.query.search)
    if (route.query.tags) params.tags = String(route.query.tags)
    if (route.query.sort) params.sort = String(route.query.sort)
    if (route.query.fav) params.fav = String(route.query.fav)
    if (route.query.dur_min) params.dur_min = String(route.query.dur_min)
    if (route.query.dur_max) params.dur_max = String(route.query.dur_max)
    video.value = await fetchVideoDetail(vid.value, params)
    favStore.loadFromItems([video.value])
    tags.value = [...(video.value.tags_list || [])]
    document.title = `${video.value.filename} — MediaVault`
  } catch {
    video.value = null
  }
}

async function saveTags() {
  tagSaving.value = true
  try {
    await retagVideo(vid.value, tags.value)
    if (video.value) video.value.tags_list = [...tags.value]
  } catch { /* ignore */ }
  finally { tagSaving.value = false }
}

function toggleFav() {
  if (video.value) favStore.toggle(video.value.hash)
}

function goPrev() {
  autoplay.value = true
  if (video.value?.prev_vid) router.push({ path: `/video/${video.value.prev_vid}`, query: route.query })
}
function goNext() {
  autoplay.value = true
  if (video.value?.next_vid) router.push({ path: `/video/${video.value.next_vid}`, query: route.query })
}

function onVideoEnded() {
  if (settings.autoPlayNext && video.value?.next_vid) {
    autoplay.value = true
    router.push({ path: `/video/${video.value.next_vid}`, query: route.query })
  }
}

function toggleFs() {
  if (document.fullscreenElement) {
    document.exitFullscreen()
  } else if (playerRef.value) {
    playerRef.value.enterFullscreen()
  }
}

// ── 触摸滑动切换视频 ──
let touchStartX = 0, touchStartY = 0
function onTouchStart(e: TouchEvent) {
  touchStartX = e.touches[0].clientX; touchStartY = e.touches[0].clientY
}
function onTouchEnd(e: TouchEvent) {
  const dx = e.changedTouches[0].clientX - touchStartX
  const dy = e.changedTouches[0].clientY - touchStartY
  if (Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > 50) {
    if (dx < 0) goNext()
    else goPrev()
  }
}

const metaRows = [
  { key: 'file_size', label: '大小', color: '#34d399' },
  { key: 'duration_min', label: '时长', color: '#60a5fa' },
  { key: 'vcodec', label: '视频编码', color: '#e9a040' },
  { key: 'acodec', label: '音频编码', color: '#e9a040' },
  { key: 'width', label: '分辨率', color: '#a78bfa' },
  { key: 'bitrate', label: '码率', color: '#34d399' },
  { key: 'added_at', label: '入库日期', color: '#a78bfa' },
]

onMounted(() => {
  load()
  // 加载标签列表供 TagFilterButton 使用
  fetchTags().then(ts => { allTags.value = ts; tagsStore.hydrate(ts) }).catch(() => {})
})

// SPA 导航 prev/next → vid 变但组件复用 → 重载元数据
watch(vid, (newVid) => {
  if (!newVid) return  // 返回列表时 vid 变 undefined，跳过
  load()
})

</script>

<template>
  <div v-if="!video" class="loading-wrap">加载中...</div>

  <template v-else>
    <!-- 顶栏 -->
    <div class="topbar">
      <div class="topbar-inner">
        <a @click="router.back()" class="back-btn">← 返回</a>
        <span class="fn">{{ video.filename }}</span>
        <span v-if="video.pos_info" class="pos">
          {{ video.pos_info.pos }} / {{ video.pos_info.total }}
        </span>
        <button v-if="video.pos_info?.has_prev" @click="goPrev" class="nav-btn">◀</button>
        <button v-if="video.pos_info?.has_next" @click="goNext" class="nav-btn">▶</button>
        <button @click="toggleFs" class="nav-btn fs-btn" title="全屏">⛶</button>
        <button @click="toggleFav" class="fav-btn">{{ favStore.isFav(video.hash) ? '❤️' : '🤍' }}</button>
        <button @click="showPlaylist = !showPlaylist" class="pl-btn">☰</button>
      </div>
    </div>

    <!-- 播放器 — VR 标签检测 → 自动切换 -->
    <div class="player-area" @touchstart="onTouchStart" @touchend="onTouchEnd">
      <VrPlayer
        v-if="isVR"
        ref="playerRef"
        :src="`${MV_BASE}/stream/${vid}`"
        :poster="video.thumb_url"
        :autoplay="autoplay"
        :is360="vrIs360"
        :isSBS="vrIsSBS"
        :isOU="vrIsOU"
        @ended="onVideoEnded"
      />
      <VideoPlayer
        v-else
        ref="playerRef"
        :src="`${MV_BASE}/stream/${vid}`"
        :poster="video.thumb_url"
        :autoplay="autoplay"
        @ended="onVideoEnded"
      />
    </div>

    <!-- 播放列表侧边栏 -->
    <div :class="['playlist-panel', { open: showPlaylist }]">
      <div class="pl-header">
        <span>播放列表 ({{ video.playlist.length }})</span>
        <button @click="showPlaylist = false">✕</button>
      </div>
      <div class="pl-list">
        <a
          v-for="(p, i) in video.playlist" :key="p.id"
          :href="`${MV_BASE}/video/${p.id}`" :class="['pl-item', { current: p.id === vid }]"
          @click.prevent="router.push({ path: `/video/${p.id}`, query: route.query })"
        >
          <span class="pl-num">{{ i + 1 }}</span>
          <span class="pl-name">{{ p.filename }}</span>
        </a>
      </div>
    </div>

    <!-- 信息面板 -->
    <div class="info-panel">
      <div class="ip-section">
        <!-- 已选标签 -->
        <div class="tag-chips" v-if="tags.length">
          <TagChip
            v-for="t in tags" :key="t"
            :name="t" :color="tagsStore.getColor(t)"
            :active="true"
          />
        </div>
        <div class="tag-row">
          <TagFilterButton v-model="tags" :allTags="allTags" />
          <button @click="saveTags" :disabled="tagSaving" class="save-tags-btn">
          {{ tagSaving ? '保存中...' : '保存标签' }}
        </button>
        </div>
      </div>

      <div class="ip-section meta-grid">
        <div v-for="m in metaRows" :key="m.key" class="meta-item">
          <span class="meta-label">{{ m.label }}</span>
          <span class="meta-val" :style="{ color: m.color }">
            {{ formatMeta(m.key, (video as any)[m.key]) }}
          </span>
        </div>
      </div>

      <div class="ip-section">
        <div class="path-text">{{ video.path }}</div>
      </div>

      <div v-if="Object.keys(video.cat_recs).length" class="ip-section">
        <div v-for="(recs, tagName) in video.cat_recs" :key="tagName" class="rec-group">
          <h4>{{ tagName }} 相关推荐</h4>
          <div class="rec-row">
            <a
              v-for="r in recs" :key="r.id"
              :href="`${MV_BASE}/video/${r.id}`" class="rec-card"
              @click.prevent="router.push({ path: `/video/${r.id}`, query: route.query })"
            >
              <div class="rec-thumb">
                <img v-if="r.thumb_url" :src="r.thumb_url" loading="lazy" />
                <svg v-else width="24" height="24" viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5L8 5.5z" fill="#60a5fa"/></svg>
              </div>
              <div class="rec-name">{{ r.filename }}</div>
            </a>
          </div>
        </div>
      </div>
    </div>
  </template>
</template>

<style scoped>
.loading-wrap { text-align: center; padding: 100px; color: var(--text-muted); }

.topbar {
  position: sticky; top: 0; z-index: 100;
  background: color-mix(in srgb, var(--surface) 92%, transparent);
  backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border); padding: 0 20px;
}
.topbar-inner { display: flex; align-items: center; height: 48px; gap: 10px; }
.back-btn { color: #60a5fa; font-size: 13px; cursor: pointer; font-weight: 600; }
.fn { font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 14px); font-weight: 700; color: var(--mv-font-color, #93c5fd); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pos { font-size: 11px; color: #60a5fa; font-weight: 600; }
.nav-btn, .pl-btn {
  background: var(--card); border: 1px solid var(--border);
  color: #93c5fd; padding: 4px 8px; border-radius: 6px;
  font-size: 13px; cursor: pointer;
}
.fav-btn { font-size: 18px; background: none; border: none; padding: 2px 4px; cursor: pointer; color: #e94560; }
.nav-btn:hover, .pl-btn:hover { border-color: #60a5fa; color: #bfdbfe; background: rgba(96,165,250,0.1); }

/* 播放器 */
.player-area { max-width: 100%; margin: 0 auto; }
@media (min-width: 1025px) { .player-area { max-width: 1000px; margin: 20px auto 0; } }

/* 播放列表 */
.playlist-panel {
  position: fixed; top: 0; right: -340px; width: 340px; height: 100vh; z-index: 300;
  background: rgba(10,15,26,.97); border-left: 1px solid var(--border);
  display: flex; flex-direction: column; transition: right .25s;
}
.playlist-panel.open { right: 0; }
.pl-header {
  padding: 14px 16px; border-bottom: 1px solid var(--border);
  display: flex; justify-content: space-between; align-items: center;
  font-size: 14px; font-weight: 600;
}
.pl-header button { background: none; border: none; color: var(--text-dim); cursor: pointer; font-size: 16px; }
.pl-list { flex: 1; overflow-y: auto; padding: 4px 0; }
.pl-item {
  display: flex; gap: 10px; padding: 8px 16px; font-size: 12px;
  color: var(--text-dim); text-decoration: none; transition: all .15s;
  align-items: center;
}
.pl-item:hover { background: rgba(255,255,255,0.04); color: var(--text); }
.pl-item.current { background: rgba(96,165,250,0.1); color: #bfdbfe; }
.pl-num { width: 24px; text-align: right; color: var(--text-muted); font-size: 10px; }
.pl-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* 信息面板 */
.info-panel { max-width: 900px; margin: 24px auto 40px; padding: 0 16px; }
.ip-section { margin-bottom: 20px; }
.tag-chips { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
.tag-row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.save-tags-btn {
  background: linear-gradient(135deg, #a855f7, #7c3aed);
  border: none; color: #fff; padding: 10px 20px; border-radius: 8px;
  font-size: 13px; font-weight: 600; cursor: pointer; transition: all .2s;
  white-space: nowrap;
}
.save-tags-btn:hover:not(:disabled) { box-shadow: 0 0 16px rgba(168,85,247,0.3); }
.save-tags-btn:disabled { opacity: .6; }

.meta-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.meta-item {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 8px; padding: 10px 14px;
  display: flex; flex-direction: column; gap: 4px;
}
.meta-label { font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; }
.meta-val { font-size: 14px; font-weight: 600; }

.path-text {
  font-size: 11px; color: #a78bfa;
  word-break: break-all; background: var(--card); padding: 10px 14px; border-radius: 8px;
}

.rec-group { margin-bottom: 18px; }
.rec-group h4 {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  color: var(--mv-font-color, #e9a040); margin-bottom: 8px; font-weight: 700;
}
.rec-row { display: flex; gap: 8px; overflow-x: auto; padding-bottom: 4px; }
.rec-card {
  flex: 0 0 130px; background: var(--card); border: 1px solid var(--border);
  border-radius: 8px; overflow: hidden; text-decoration: none;
  transition: all .2s;
}
.rec-card:hover { border-color: var(--blue); transform: translateY(-2px); }
.rec-thumb {
  width: 100%; height: 78px; background: #0a0f1a;
  display: flex; align-items: center; justify-content: center;
}
.rec-thumb img { width: 100%; height: 100%; object-fit: cover; }
.rec-name {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 10px);
  color: var(--mv-font-color, var(--text-dim)); padding: 6px 8px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}

@media (max-width: 768px) {
  .topbar { padding: 0 10px; }
  .topbar-inner { gap: 6px; }
  .fn { font-size: 12px; }
  .pos { display: none; }
  .nav-btn, .pl-btn { padding: 3px 6px; font-size: 11px; }
  .info-panel { margin: 16px auto 32px; }
  .meta-grid { grid-template-columns: repeat(2, 1fr); gap: 6px; }
  .playlist-panel { width: 280px; right: -280px; }
}

@media (max-width: 480px) {
  .topbar { padding: 0 8px; }
  .topbar-inner { gap: 4px; }
  .fs-btn { display: none; }
  .fn { font-size: 11px; max-width: 120px; }
  .meta-grid { grid-template-columns: 1fr; }
}
</style>
