<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchAlbumDetail, fetchNextAlbum, type AlbumDetail } from '@/api/album'
import { fetchSeriesDetail, type SeriesDetailItem } from '@/api/series'
import { useFavStore } from '@/stores/fav'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()

const aid = computed(() => route.params.aid as string)
const seriesName = computed(() => (route.query.series as string) || '')

// ── 系列侧边栏 ──
const seriesItems = ref<SeriesDetailItem[]>([])
const sidebarOpen = ref(false)
let hideTimer: ReturnType<typeof setTimeout> | null = null

async function loadSeriesSidebar() {
  if (!seriesName.value) return
  try {
    const d = await fetchSeriesDetail(seriesName.value, 'image')
    seriesItems.value = d.items || []
  } catch { /* ignore */ }
}
function showSidebar() { if (hideTimer) { clearTimeout(hideTimer); hideTimer = null }; sidebarOpen.value = true }
function hideSidebar() { hideTimer = setTimeout(() => { sidebarOpen.value = false }, 300) }
function goToEpisode(ep: SeriesDetailItem) {
  sidebarOpen.value = false
  router.push({ path: `/image/${ep.item_id}/gallery`, query: { series: seriesName.value } })
}

const albumInfo = ref<Record<string, { name: string; total: number }>>({})

const titleBar = ref('')
const pageInfo = ref('')
const isFav = ref(false)
const autoPlay = ref(false)
const autoSpeed = ref(20)
const lastAid = ref(aid.value)
const busy = ref(false)

const gallery = ref<HTMLElement>()

let autoTimer: ReturnType<typeof setInterval> | null = null
let lastTitle = ''
let scrollTicking = false

function loadAlbum(aidVal: string, name: string, total: number, urls: string[]) {
  albumInfo.value[aidVal] = { name, total }
  urls.forEach(url => {
    const img = new Image()
    img.src = url
    img.onload = img.onerror = () => {
      if (img.naturalWidth > 0 && gallery.value) {
        gallery.value.appendChild(img)
      }
    }
  })
}

async function doFetch() {
  if (busy.value) return
  busy.value = true
  try {
    const d = await fetchNextAlbum(lastAid.value)
    if (!d.aid) { busy.value = false; return }
    lastAid.value = d.aid
    loadAlbum(d.aid, d.name, d.image_count, d.images)
  } catch { /* ignore */ }
  busy.value = false
}

function onScroll() {
  if (scrollTicking) return
  scrollTicking = true
  requestAnimationFrame(() => {
    if (!gallery.value) { scrollTicking = false; return }
    const imgs = gallery.value.querySelectorAll('img')
    for (let i = 0; i < imgs.length; i++) {
      const r = imgs[i].getBoundingClientRect()
      if (r.bottom > 0 && r.top < window.innerHeight) {
        const m = imgs[i].src.match(/\/album_img\/([^/]+)\//)
        if (m) {
          const a = albumInfo.value[m[1]]
          if (a && a.name !== lastTitle) {
            lastTitle = a.name
            titleBar.value = a.name
            pageInfo.value = `${a.total} 张`
          }
        }
        break
      }
    }
    if (document.body.scrollHeight - window.innerHeight - window.scrollY < 2000 && !busy.value) {
      doFetch()
    }
    scrollTicking = false
  })
}

async function toggleFav() {
  const hash = albumInfo.value[aid.value] ? aid.value : ''
  if (!hash) return
  const result = await favStore.toggle(hash)
  isFav.value = result
}

async function loadInitialAlbum(id: string) {
  if (gallery.value) gallery.value.innerHTML = ''
  albumInfo.value = {}
  lastTitle = ''
  busy.value = false
  lastAid.value = id

  try {
    const album = await fetchAlbumDetail(id)
    albumInfo.value[id] = { name: album.name, total: album.image_count }
    titleBar.value = album.name
    pageInfo.value = `${album.image_count} 张`
    isFav.value = album.is_fav
    document.title = `${album.name} — MediaVault`
    lastTitle = album.name

    if (album.images.length > 0) loadAlbum(id, album.name, album.image_count, album.images)
    for (let i = 0; i < 4; i++) await doFetch()
  } catch { /* ignore */ }
}

onMounted(async () => {
  await loadInitialAlbum(aid.value)
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('keydown', onKeydown)
  document.addEventListener('mousemove', onMouseMove)
  loadSeriesSidebar()
})

// 系列选集跳转 — 清空画廊加载新图集
watch(aid, (newAid) => {
  if (newAid) loadInitialAlbum(newAid)
})

function toggleAutoPlay() {
  autoPlay.value = !autoPlay.value
  if (autoPlay.value) {
    autoTimer = setInterval(() => { window.scrollBy(0, autoSpeed.value) }, 33)
  } else {
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null }
  }
}
function changeSpeed(v: number) { autoSpeed.value = v }

function toggleImmersive() { document.body.classList.toggle('immersive') }

function onKeydown(e: KeyboardEvent) {
  if (e.key === '+' || e.key === '=') { e.preventDefault(); autoSpeed.value = Math.min(100, autoSpeed.value + 5) }
  if (e.key === '-') { e.preventDefault(); autoSpeed.value = Math.max(1, autoSpeed.value - 5) }
}

function onMouseMove() {
  if (!document.body.classList.contains('immersive')) return
  const tb = document.querySelector('.topbar')
  if (tb) tb.classList.add('show')
  document.body.classList.add('show-cursor')
  clearTimeout((window as any)._imTimer)
  ;(window as any)._imTimer = setTimeout(() => {
    if (tb) tb.classList.remove('show')
    document.body.classList.remove('show-cursor')
  }, 2000)
}

onMounted(async () => {
  try {
    const album = await fetchAlbumDetail(aid)
    albumInfo.value[aid] = { name: album.name, total: album.image_count }
    titleBar.value = album.name
    pageInfo.value = `${album.image_count} 张`
    isFav.value = album.is_fav
    document.title = `${album.name} — MediaVault`
    lastTitle = album.name

    if (album.images.length > 0) {
      loadAlbum(aid, album.name, album.image_count, album.images)
    }
    for (let i = 0; i < 4; i++) await doFetch()
  } catch { /* ignore */ }

  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('keydown', onKeydown)
  document.addEventListener('mousemove', onMouseMove)
})

onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('mousemove', onMouseMove)
  if (autoTimer) clearInterval(autoTimer)
  document.body.classList.remove('immersive', 'show-cursor')
})
</script>

<template>
  <div class="topbar">
    <div class="topbar-inner">
      <a href="javascript:history.back()" class="back-link">← 图集</a>
      <span class="fn">{{ titleBar }}</span>
      <span class="info">{{ pageInfo }}</span>
      <input type="range" min="1" max="100" :value="autoSpeed"
        @input="changeSpeed(Number(($event.target as HTMLInputElement).value))" class="speed-slider" />
      <span class="speed-label">{{ autoSpeed }}</span>
      <button @click="toggleImmersive" class="im-btn" title="沉浸模式">⛶</button>
      <button @click="toggleAutoPlay" :class="autoPlay ? 'active' : ''" class="ap-btn">
        {{ autoPlay ? '⏸ 暂停' : '▶ 自动播放' }}
      </button>
      <button @click="toggleFav" class="fav-btn" :style="{ color: isFav ? '#e94560' : '#596880' }">
        {{ isFav ? '❤️' : '🤍' }}
      </button>
    </div>
  </div>

  <div ref="gallery" class="gallery"></div>
  <div id="loadStatus" v-if="busy">加载中...</div>

  <!-- 系列选集侧边栏 -->
  <div v-if="seriesName" class="sidebar-trigger" @mouseenter="showSidebar" @mouseleave="hideSidebar">
    <span class="trigger-btn" v-if="!sidebarOpen" @click="sidebarOpen = true">选集</span>
    <Transition name="slide">
      <div v-if="sidebarOpen" class="sidebar-panel" @mouseenter="showSidebar">
        <div class="sidebar-header">
          <span>{{ seriesName }}</span>
          <button class="sidebar-close" @click="sidebarOpen = false">✕</button>
        </div>
        <div class="sidebar-list">
          <button
            v-for="ep in seriesItems" :key="ep.item_id"
            :class="['sidebar-ep', { active: aid === ep.item_id }]"
            @click="goToEpisode(ep)"
          >
            <span class="sep-num">{{ ep.ep_num }}</span>
            <span class="sep-name">{{ ep.name }}</span>
          </button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.topbar {
  position: sticky; top: 0; z-index: 100;
  background: rgba(6,11,20,.95); backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border); padding: 0 20px;
}
.topbar-inner { max-width: 100%; margin: 0 auto; display: flex; align-items: center; height: 48px; gap: 10px; }
.back-link { color: var(--amber); text-decoration: none; font-size: 13px; cursor: pointer; }
.fn { font-size: 14px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 1; color: #ff4088; }
.info { font-size: 11px; color: var(--text-muted); white-space: nowrap; }
.speed-slider { width: 60px; accent-color: var(--amber); cursor: pointer; }
.speed-label { font-size: 10px; color: var(--text-muted); min-width: 22px; }
.im-btn { background: var(--card); border: 1px solid var(--border); color: var(--text-dim); padding: 4px 8px; border-radius: 6px; font-size: 14px; cursor: pointer; }
.ap-btn { background: var(--card); border: 1px solid var(--border); color: var(--text-dim); padding: 4px 10px; border-radius: 6px; font-size: 12px; cursor: pointer; white-space: nowrap; }
.ap-btn.active { background: rgba(233,160,64,0.2); border-color: var(--amber); color: var(--amber); }
.fav-btn { font-size: 20px; background: none; border: none; cursor: pointer; padding: 4px 6px; }

.gallery { max-width: 900px; margin: 0 auto; }
.gallery :deep(img) { width: 100%; display: block; }
#loadStatus { text-align: center; padding: 16px; font-size: 12px; color: var(--text-muted); }

/* 系列选集侧边栏 */
.sidebar-trigger { position: fixed; top: 48px; right: 0; bottom: 0; width: 40px; z-index: 200; display: flex; align-items: center; }
.trigger-btn { writing-mode: vertical-rl; letter-spacing: 4px; padding: 12px 6px; border-radius: 6px 0 0 6px; background: rgba(0,0,0,.5); color: #999; font-size: 12px; cursor: pointer; user-select: none; }
.trigger-btn:hover { background: rgba(0,0,0,.7); color: #fff; }
.sidebar-panel { position: absolute; top: 0; right: 0; bottom: 0; width: 260px; background: rgba(10,15,26,.95); backdrop-filter: blur(24px) saturate(180%); border-left: 1px solid rgba(255,255,255,0.06); display: flex; flex-direction: column; box-shadow: -8px 0 40px rgba(0,0,0,.6); }
.sidebar-header { display: flex; justify-content: space-between; align-items: center; padding: 14px; font-size: 13px; font-weight: 700; color: var(--text); border-bottom: 1px solid rgba(255,255,255,0.06); flex-shrink: 0; }
.sidebar-close { background: none; border: none; color: var(--text-muted); font-size: 16px; cursor: pointer; padding: 2px 6px; border-radius: 4px; }
.sidebar-close:hover { color: var(--text); background: rgba(255,255,255,0.05); }
.sidebar-list { flex: 1; overflow-y: auto; padding: 6px 0; }
.sidebar-ep { display: flex; gap: 10px; align-items: center; width: 100%; padding: 9px 14px; border: none; background: transparent; color: var(--text-dim); font-size: 12px; cursor: pointer; text-align: left; transition: all .15s; font-family: var(--mv-font, inherit); }
.sidebar-ep:hover { background: rgba(255,255,255,0.04); color: var(--text); }
.sidebar-ep.active { background: rgba(233,160,64,0.12); color: #f0b860; }
.sep-num { color: var(--text-muted); font-size: 10px; min-width: 22px; text-align: right; }
.sep-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.slide-enter-active { transition: all .25s; }
.slide-leave-active { transition: all .2s ease; }
.slide-enter-from { transform: translateX(100%); }
.slide-leave-to { transform: translateX(100%); }
</style>

<style>
body.immersive .topbar { position: fixed; top: -60px; transition: top .3s; background: rgba(0,0,0,.85); border: none; }
body.immersive .topbar.show { top: 0; }
body.immersive .gallery { max-width: 100%; }
body.immersive #loadStatus { display: none; }
body.immersive { cursor: none; }
body.immersive.show-cursor { cursor: default; }
</style>
