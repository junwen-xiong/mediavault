<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchAlbumDetail, retagAlbum, type AlbumDetail } from '@/api/album'
import { MV_BASE } from '@/api/client'
import { useFavStore } from '@/stores/fav'
import TagFilterButton from '@/components/TagFilterButton.vue'
import TagChip from '@/components/TagChip.vue'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useTagsStore } from '@/stores/tags'
import { fetchSeries, fetchAlbumSeries, addAlbumToSeries } from '@/api/series'
import PhotoSwipe from 'photoswipe'
import PhotoSwipeLightbox from 'photoswipe/lightbox'
import 'photoswipe/style.css'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()

const aid = computed(() => route.params.aid as string)
const album = ref<AlbumDetail | null>(null)
const currentIdx = ref(0)
const tags = ref<string[]>([])
const tagSaving = ref(false)
const allTags = ref<TagInfo[]>([])
const tagsStore = useTagsStore()
const autoPlay = ref(false)
let autoTimer: ReturnType<typeof setInterval> | null = null
let lightbox: PhotoSwipeLightbox | null = null

// ── 系列 ──
const showSeriesDlg = ref(false)
const albumSeries = ref<string[]>([])
const allSeriesNames = ref<string[]>([])
const newSeriesName = ref('')
const seriesAdding = ref(false)
const seriesError = ref('')

const images = computed(() => album.value?.images || [])
const hasPrev = computed(() => currentIdx.value > 0)
const hasNext = computed(() => currentIdx.value < images.value.length - 1)
// 只预加载后面两张，翻页不白屏，也不会把整本图预读进内存
const preloadUrls = computed(() =>
  images.value.slice(currentIdx.value + 1, currentIdx.value + 3))

function thumbUrl(i: number): string {
  const base = images.value[i] || ''
  return base ? `${base}?full=thumb` : ''
}

const loadError = ref('')

async function load() {
  try {
    album.value = await fetchAlbumDetail(aid.value)
    loadError.value = ''
    favStore.loadFromItems([album.value])
    tags.value = [...(album.value.tags_list || [])]
    document.title = `${album.value.name} — MediaVault`
  } catch {
    album.value = null
    loadError.value = '图集不存在或加载失败'
  }
}

function initLightbox() {
  if (lightbox) lightbox.destroy()
  lightbox = new PhotoSwipeLightbox({
    gallery: '#gallery-container',
    children: 'a',
    pswpModule: PhotoSwipe,
    bgOpacity: 1,
    padding: { top: 0, bottom: 0, left: 0, right: 0 },
  })
  lightbox.init()
  // PhotoSwipe 打开/关闭时同步 currentIdx
  lightbox.on('change', () => {
    if (lightbox?.pswp) currentIdx.value = lightbox.pswp.currIndex
  })
  lightbox.on('close', () => {
    if (lightbox?.pswp) currentIdx.value = lightbox.pswp.currIndex
  })
}

async function saveTags() {
  tagSaving.value = true
  try {
    await retagAlbum(aid.value, tags.value)
    if (album.value) album.value.tags_list = [...tags.value]
  } catch { /* ignore */ }
  finally { tagSaving.value = false }
}

function toggleFav() {
  if (album.value) favStore.toggle(album.value.hash)
}

async function openSeriesDlg() {
  seriesError.value = ''
  newSeriesName.value = ''
  showSeriesDlg.value = true
  try {
    const [series, current] = await Promise.all([
      fetchSeries(),
      fetchAlbumSeries(aid.value),
    ])
    allSeriesNames.value = series.filter(s => s.image_count > 0).map(s => s.name)
    albumSeries.value = current
  } catch { /* ignore */ }
}

async function doAddToSeries(name: string) {
  const sn = name.trim()
  if (!sn) return
  seriesAdding.value = true
  seriesError.value = ''
  try {
    const ok = await addAlbumToSeries(sn, aid.value)
    if (ok) {
      albumSeries.value = [...new Set([...albumSeries.value, sn])]
      newSeriesName.value = ''
    } else {
      seriesError.value = '添加失败'
    }
  } catch {
    seriesError.value = '请求失败'
  } finally {
    seriesAdding.value = false
  }
}

function goPrev() { if (hasPrev.value) currentIdx.value-- }
function goNext() { if (hasNext.value) currentIdx.value++ }
function goTo(idx: number) { currentIdx.value = Math.max(0, Math.min(idx, images.value.length - 1)) }

function toggleAutoPlay() {
  autoPlay.value = !autoPlay.value
  if (autoPlay.value) {
    autoTimer = setInterval(() => {
      if (hasNext.value) currentIdx.value++
      else { autoPlay.value = false; if (autoTimer) clearInterval(autoTimer) }
    }, 2000)
  } else {
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null }
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'ArrowLeft') goPrev()
  else if (e.key === 'ArrowRight') goNext()
}

onMounted(() => {
  load().then(() => initLightbox())
  window.addEventListener('keydown', onKeydown)
  fetchTags().then(ts => { allTags.value = ts; tagsStore.hydrate(ts) }).catch(() => {})
})

// SPA 导航切换图集 → aid 变但组件复用 → 重载元数据 + 重建灯箱
watch(aid, (newAid) => {
  if (!newAid) return  // 返回列表时 aid 变 undefined，跳过
  currentIdx.value = 0
  if (autoTimer) { clearInterval(autoTimer); autoTimer = null; autoPlay.value = false }
  load().then(() => initLightbox())
})

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
  if (autoTimer) clearInterval(autoTimer)
  if (lightbox) { lightbox.destroy(); lightbox = null }
})
</script>

<template>
  <div v-if="!album" class="loading-wrap">{{ loadError || '加载中...' }}</div>

  <template v-else>
    <!-- 顶栏 — 始终可见，sticky 置顶 -->
    <div class="topbar">
      <div class="topbar-inner">
        <a @click="router.back()" class="back-btn">← 返回</a>
        <span class="fn">{{ album.name }}</span>
        <span class="info">{{ images.length }} 张 · {{ currentIdx + 1 }}/{{ images.length }}</span>
        <button @click="router.push(`/image/${aid}/gallery`)" class="gallery-btn">画廊</button>
        <button v-if="hasPrev" @click="goPrev" class="nav-btn">◀</button>
        <button v-if="hasNext" @click="goNext" class="nav-btn">▶</button>
        <button @click="toggleAutoPlay" :class="{ active: autoPlay }" class="ap-btn">
          {{ autoPlay ? '⏸' : '▶' }}
        </button>
        <button @click="toggleFav" class="fav-btn">
          {{ favStore.isFav(album.hash) ? '❤️' : '🤍' }}
        </button>
        <button @click="openSeriesDlg" class="series-top-btn" title="加入系列">
          📺
        </button>
      </div>
    </div>

    <!-- 主图区 + PhotoSwipe 灯箱（点击进入全屏浏览，双指缩放+左右滑动）
         只渲染当前一张大图：整本 200~500 张图一次性加载会直接把手机浏览器拖爆。 -->
    <div class="viewer" id="gallery-container">
      <img
        v-if="images.length"
        :src="images[currentIdx]"
        :alt="`${currentIdx + 1}`"
        class="main-img"
      />
      <!-- PhotoSwipe 需要每个索引都有一个 <a> 作为入口，这里用透明热区铺满主图 -->
      <a
        v-for="(img, i) in images" :key="`hit-${i}`"
        :href="img"
        :data-pswp-width="1200"
        :data-pswp-height="800"
        class="pswp-hit"
        v-show="i === currentIdx"
      ></a>
      <!-- 预加载后两张，翻页不白屏 -->
      <img
        v-for="(u, k) in preloadUrls" :key="`pre-${k}`"
        :src="u" class="preload-img" alt=""
      />
      <div v-if="!images.length" class="placeholder">🖼</div>
    </div>

    <!-- 缩略图条：必须走 ?full=thumb，否则每张都是原图，一本写真就是几百 MB -->
    <div class="thumb-strip">
      <img
        v-for="(img, i) in images" :key="`thumb-${i}`"
        :src="thumbUrl(i)" :class="{ active: i === currentIdx }"
        @click="goTo(i)" loading="lazy"
      />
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
          <button @click="saveTags" :disabled="tagSaving" class="save-btn">
          {{ tagSaving ? '保存中...' : '保存标签' }}
        </button>
        </div>
      </div>

      <div class="ip-section meta-row">
        <div class="meta-item">
          <span class="meta-label">文件大小</span>
          <span class="meta-val" style="color:#34d399">{{ album.size_mb }}</span>
        </div>
        <div class="meta-item">
          <span class="meta-label">图片数量</span>
          <span class="meta-val" style="color:#60a5fa">{{ images.length }}</span>
        </div>
        <div class="meta-item">
          <span class="meta-label">路径</span>
          <span class="meta-val path" style="color:#a78bfa">{{ album.path }}</span>
        </div>
      </div>

      <div v-if="Object.keys(album.cat_recs).length" class="ip-section">
        <div v-for="(recs, tagName) in album.cat_recs" :key="tagName" class="rec-group">
          <h4>{{ tagName }} 相关推荐</h4>
          <div class="rec-row">
            <a
              v-for="r in recs" :key="r.id"
              :href="`${MV_BASE}/image/${r.id}`" class="rec-card"
              @click.prevent="router.push(`/image/${r.id}`)"
            >
              <div class="rec-thumb">
                <img v-if="r.has_cover" :src="r.thumb_url" loading="lazy" />
              </div>
              <div class="rec-name">{{ r.name }}</div>
            </a>
          </div>
        </div>
      </div>
    </div>

    <!-- 系列弹窗 -->
    <div v-if="showSeriesDlg" class="series-overlay" @click.self="showSeriesDlg = false">
      <div class="series-dialog">
        <div class="sd-header">
          <span>📺 {{ albumSeries.length ? '管理系列' : '加入系列' }}</span>
          <button @click="showSeriesDlg = false" class="sd-close">✕</button>
        </div>

        <!-- 已加入的系列 -->
        <div v-if="albumSeries.length" class="sd-current">
          <div class="sd-label">已加入：</div>
          <div class="sd-chips">
            <span v-for="s in albumSeries" :key="s" class="sd-chip">{{ s }}</span>
          </div>
        </div>

        <!-- 选择已有系列 -->
        <div v-if="allSeriesNames.length" class="sd-section">
          <div class="sd-label">选择已有系列：</div>
          <div class="sd-list">
            <button
              v-for="s in allSeriesNames" :key="s"
              @click="doAddToSeries(s)"
              :disabled="seriesAdding"
              class="sd-item"
            >{{ s }}</button>
          </div>
        </div>

        <!-- 新建系列 -->
        <div class="sd-section">
          <div class="sd-label">新建系列：</div>
          <div class="sd-new-row">
            <input
              v-model="newSeriesName"
              @keyup.enter="doAddToSeries(newSeriesName)"
              placeholder="输入系列名..."
              class="sd-input"
            />
            <button
              @click="doAddToSeries(newSeriesName)"
              :disabled="seriesAdding || !newSeriesName.trim()"
              class="sd-add-btn"
            >{{ seriesAdding ? '...' : '创建并加入' }}</button>
          </div>
        </div>

        <div v-if="seriesError" class="sd-error">{{ seriesError }}</div>
      </div>
    </div>
  </template>
</template>

<style scoped>
.loading-wrap { text-align: center; padding: 100px; color: var(--text-muted); }

/* 顶栏 — sticky 始终置顶 */
.topbar {
  position: sticky; top: 0; z-index: 200;
  background: rgba(2,5,16,.95); backdrop-filter: blur(12px);
  border-bottom: 1px solid rgba(233,160,64,0.2); padding: 0 16px;
}
.topbar-inner { display: flex; align-items: center; height: 48px; gap: 10px; }
.back-btn { color: #f0b860; font-size: 13px; cursor: pointer; }
.fn { font-size: 14px; font-weight: 600; color: #f0c878; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.info { font-size: 11px; color: #a08050; font-weight: 600; }
.nav-btn, .ap-btn, .gallery-btn {
  background: rgba(233,160,64,0.12); border: 1px solid rgba(233,160,64,0.3);
  color: #f0b860; padding: 5px 10px; border-radius: 6px; font-size: 12px; cursor: pointer;
  text-decoration: none;
}
.gallery-btn { background: rgba(233,160,64,0.2); font-weight: 600; }
.ap-btn.active { background: rgba(233,160,64,0.25); border-color: var(--amber); }
.fav-btn { font-size: 20px; background: none; border: none; cursor: pointer; padding: 2px 4px; }

/* 主图区 */
.viewer {
  position: relative;
  display: flex; align-items: center; justify-content: center;
  min-height: calc(100vh - 48px - 72px); /* 顶栏48 + 缩略图条72 */
  cursor: zoom-in; background: #000;
}
.viewer .main-img { max-width: 100%; max-height: calc(100vh - 120px); object-fit: contain; pointer-events: none; }
.viewer .pswp-hit { position: absolute; inset: 0; display: block; }
.viewer .preload-img { display: none; }
.placeholder { font-size: 72px; color: #1a2840; }

/* 缩略图条 */
.thumb-strip {
  position: sticky; bottom: 0; z-index: 50;
  background: rgba(2,5,16,.92); border-top: 1px solid rgba(233,160,64,0.15);
  padding: 8px; display: flex; gap: 4px; overflow-x: auto;
}
.thumb-strip img {
  height: 56px; border-radius: 4px; cursor: pointer;
  border: 2px solid transparent; opacity: .5; transition: all .2s;
}
.thumb-strip img:hover { opacity: .8; border-color: rgba(233,160,64,0.4); }
.thumb-strip img.active { opacity: 1; border-color: var(--amber); box-shadow: 0 0 8px rgba(233,160,64,0.2); }

/* 信息面板 */
.info-panel { max-width: 900px; margin: 24px auto 40px; padding: 0 16px; }
.ip-section { margin-bottom: 20px; }
.tag-chips { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
.tag-row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.save-btn {
  background: linear-gradient(135deg, #a855f7, #7c3aed);
  border: none; color: #fff; padding: 10px 20px; border-radius: 8px;
  font-size: 13px; font-weight: 600; cursor: pointer; transition: all .2s;
  white-space: nowrap;
}
.save-btn:hover:not(:disabled) { box-shadow: 0 0 16px rgba(168,85,247,0.3); }
.save-btn:disabled { opacity: .6; }
.meta-row { display: flex; gap: 10px; flex-wrap: wrap; }
.meta-item {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 8px; padding: 10px 14px; flex: 1; min-width: 180px;
}
.meta-label { font-size: 10px; color: var(--text-muted); display: block; margin-bottom: 4px; }
.meta-val { font-size: 14px; font-weight: 600; }
.path { font-size: 11px; word-break: break-all; }

.rec-group { margin-bottom: 18px; }
.rec-group h4 { font-size: 12px; color: var(--mv-font-color, #e9a040); margin-bottom: 8px; }
.rec-row { display: flex; gap: 8px; overflow-x: auto; }
.rec-card {
  flex: 0 0 120px; background: var(--card); border: 1px solid var(--border);
  border-radius: 8px; overflow: hidden; text-decoration: none;
  transition: all .2s;
}
.rec-card:hover { border-color: var(--amber); transform: translateY(-2px); }
.rec-thumb {
  width: 100%; height: 72px; background: #0a0f1a;
  display: flex; align-items: center; justify-content: center;
}
.rec-thumb img { width: 100%; height: 100%; object-fit: cover; }
.rec-name { font-size: 10px; padding: 6px 8px; color: var(--text-dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

@media (max-width: 768px) {
  .topbar { padding: 0 10px; }
  .topbar-inner { gap: 6px; }
  .fn { font-size: 12px; }
  .info { display: none; }
  .nav-btn, .ap-btn, .gallery-btn { padding: 3px 8px; font-size: 11px; }
  .viewer { min-height: auto; }
  .viewer .main-img { max-height: calc(100vh - 50vh); }
  .info-panel { margin: 16px auto 32px; }
  .meta-row { flex-direction: column; }
  .meta-item { min-width: 0; }
}

@media (max-width: 480px) {
  .topbar { padding: 0 8px; }
  .topbar-inner { gap: 4px; }
  .gallery-btn { display: none; }
  .fn { font-size: 11px; max-width: 140px; }
  .thumb-strip img { height: 44px; }
  .viewer .main-img { max-height: calc(100vh - 56vh); }
}

/* 系列按钮 + 弹窗 */
.series-top-btn {
  font-size: 18px; background: none; border: 1px solid rgba(168,85,247,0.25);
  border-radius: 6px; cursor: pointer; padding: 2px 6px;
  transition: all .2s; color: #c0a8e0;
}
.series-top-btn:hover { background: rgba(168,85,247,0.15); border-color: #a855f7; }
.series-overlay {
  position: fixed; inset: 0; z-index: 500;
  background: rgba(0,0,0,.6); display: flex; align-items: center; justify-content: center;
}
.series-dialog {
  background: rgba(10,15,26,.97); border: 1px solid rgba(168,85,247,0.2);
  border-radius: 14px; padding: 24px; width: 400px; max-width: 92vw;
  max-height: 85vh; overflow-y: auto;
  backdrop-filter: blur(24px);
}
.sd-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.sd-header span { font-size: 15px; font-weight: 700; color: #d8c8f8; }
.sd-close { background: none; border: none; color: var(--text-dim); font-size: 18px; cursor: pointer; }
.sd-close:hover { color: var(--text); }
.sd-label { font-size: 11px; color: var(--text-muted); margin-bottom: 8px; }
.sd-current { margin-bottom: 14px; }
.sd-chips { display: flex; gap: 6px; flex-wrap: wrap; }
.sd-chip {
  background: rgba(168,85,247,0.15); border: 1px solid rgba(168,85,247,0.3);
  color: #c084fc; padding: 4px 10px; border-radius: 6px; font-size: 12px;
  font-weight: 600;
}
.sd-section { margin-bottom: 14px; }
.sd-list { display: flex; flex-wrap: wrap; gap: 6px; }
.sd-item {
  background: var(--card); border: 1px solid var(--border);
  color: var(--text-dim); padding: 6px 12px; border-radius: 6px;
  font-size: 12px; cursor: pointer; transition: all .15s;
}
.sd-item:hover:not(:disabled) { border-color: #a855f7; color: #d8c8f8; background: rgba(168,85,247,0.1); }
.sd-item:disabled { opacity: .4; cursor: default; }
.sd-new-row { display: flex; gap: 8px; }
.sd-input {
  flex: 1; background: rgba(255,255,255,0.06); border: 1px solid var(--border);
  color: var(--text); padding: 8px 12px; border-radius: 8px; font-size: 13px;
  outline: none; transition: border .2s;
}
.sd-input:focus { border-color: #a855f7; box-shadow: 0 0 0 3px rgba(168,85,247,0.1); }
.sd-input::placeholder { color: var(--text-muted); }
.sd-add-btn {
  background: linear-gradient(135deg, #a855f7, #7c3aed);
  border: none; color: #fff; padding: 8px 16px; border-radius: 8px;
  font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap;
  transition: all .2s;
}
.sd-add-btn:hover:not(:disabled) { box-shadow: 0 0 14px rgba(168,85,247,0.3); }
.sd-add-btn:disabled { opacity: .5; cursor: default; }
.sd-error { color: #e94560; font-size: 12px; margin-top: 8px; }
</style>

