<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { fetchAlbumDetail, fetchNextAlbum, type AlbumDetail } from '@/api/album'
import { useFavStore } from '@/stores/fav'

const route = useRoute()
const favStore = useFavStore()

const aid = route.params.aid as string

// 图集信息缓存 — 用于标题追踪
const albumInfo = ref<Record<string, { name: string; total: number }>>({})

// UI 状态
const titleBar = ref('')
const pageInfo = ref('')
const isFav = ref(false)
const autoPlay = ref(false)
const autoSpeed = ref(20)
const lastAid = ref(aid)
const busy = ref(false)

// 画廊 DOM
const gallery = ref<HTMLElement>()

let autoTimer: ReturnType<typeof setInterval> | null = null
let lastTitle = ''
let scrollTicking = false

// ── 加载单个图集图片到 DOM ──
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

// ── 预加载下一个图集 ──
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

// ── 标题追踪：找屏幕上第一个可见图片 → 从 src 提取 aid → 更新标题 ──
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
    // 快到底部时预加载
    if (document.body.scrollHeight - window.innerHeight - window.scrollY < 2000 && !busy.value) {
      doFetch()
    }
    scrollTicking = false
  })
}

// ── 收藏 ──
async function toggleFav() {
  const hash = albumInfo.value[aid] ? aid : ''
  if (!hash) return
  const result = await favStore.toggle(hash)
  isFav.value = result
}

// ── 自动播放 ──
function toggleAutoPlay() {
  autoPlay.value = !autoPlay.value
  if (autoPlay.value) {
    autoTimer = setInterval(() => {
      window.scrollBy(0, autoSpeed.value)
    }, 33)
  } else {
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null }
  }
}
function changeSpeed(v: number) {
  autoSpeed.value = v
}

// ── 沉浸模式 ──
function toggleImmersive() {
  document.body.classList.toggle('immersive')
}

// ── 键盘快捷键 ──
function onKeydown(e: KeyboardEvent) {
  if (e.key === '+' || e.key === '=') {
    e.preventDefault()
    autoSpeed.value = Math.min(100, autoSpeed.value + 5)
  }
  if (e.key === '-') {
    e.preventDefault()
    autoSpeed.value = Math.max(1, autoSpeed.value - 5)
  }
}

// ── 沉浸模式鼠标 ──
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
  // 加载初始图集
  try {
    const album = await fetchAlbumDetail(aid)
    albumInfo.value[aid] = { name: album.name, total: album.image_count }
    titleBar.value = album.name
    pageInfo.value = `${album.image_count} 张`
    isFav.value = album.is_fav
    document.title = `${album.name} — MediaVault`
    lastTitle = album.name

    // 加载图片到 DOM
    if (album.images.length > 0) {
      loadAlbum(aid, album.name, album.image_count, album.images)
    }
    // 预加载后续 4 个图集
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
      <input
        type="range" min="1" max="100" :value="autoSpeed"
        @input="changeSpeed(Number(($event.target as HTMLInputElement).value))"
        class="speed-slider"
      />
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
</style>

<style>
/* 沉浸模式 — 非 scoped 以便切换 body 类 */
body.immersive .topbar { position: fixed; top: -60px; transition: top .3s; background: rgba(0,0,0,.85); border: none; }
body.immersive .topbar.show { top: 0; }
body.immersive .gallery { max-width: 100%; }
body.immersive #loadStatus { display: none; }
body.immersive { cursor: none; }
body.immersive.show-cursor { cursor: default; }
</style>
