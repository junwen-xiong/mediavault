<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { RouterLink, useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { fetchVideos, type VideoItem } from '@/api/video'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useFavStore } from '@/stores/fav'
import { useTagsStore } from '@/stores/tags'
import TagFilterButton from '@/components/TagFilterButton.vue'
import ErrorState from '@ui/components/ErrorState.vue'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()
const tagsStore = useTagsStore()

const search = ref('')
const selectedTags = ref<string[]>([])
const sort = ref('newest')
const favOnly = ref(false)
const durMin = ref('')
const durMax = ref('')
const page = ref(1)
const total = ref(0)
const totalPages = ref(1)
const items = ref<VideoItem[]>([])
const allTags = ref<TagInfo[]>([])
const loading = ref(false)
const loadError = ref('')

function buildParams(extra: Record<string, any> = {}) {
  const params: Record<string, any> = { page: page.value, limit: 50, search: search.value, sort: sort.value, ...extra }
  if (selectedTags.value.length) params.tags = selectedTags.value.join(',')
  if (favOnly.value) params.fav = '1'
  if (durMin.value) params.dur_min = durMin.value
  if (durMax.value) params.dur_max = durMax.value
  return params
}

async function load() {
  loading.value = true
  syncQuery()
  try {
    const res = await fetchVideos(buildParams())
    total.value = res.total; items.value = res.items
    totalPages.value = Math.max(1, Math.ceil(res.total / res.page_size))
    favStore.loadFromItems(res.items)
    loadError.value = ''
  } catch {
    // 静默失败会让用户看到"共 0 个视频"的空列表，误以为库是空的
    loadError.value = '视频列表加载失败，请检查后端服务或网络'
  }
  finally { loading.value = false }
}

async function loadTags() {
  try {
    const tags = await fetchTags()
    allTags.value = tags
    tagsStore.hydrate(tags)  // 同步填充标签颜色表
  } catch { /* ignore */ }
}
function applyFilters() { page.value = 1; load() }
function goPage(p: number) { page.value = p; load(); window.scrollTo({ top: 0, behavior: 'smooth' }) }
function toggleFavFilter() { favOnly.value = !favOnly.value; applyFilters() }
const vrOnly = computed(() => selectedTags.value.includes('VR'))
function toggleVrFilter() {
  if (vrOnly.value) {
    selectedTags.value = selectedTags.value.filter(t => t !== 'VR')
  } else {
    selectedTags.value = [...selectedTags.value, 'VR']
  }
  applyFilters()
}

function resetFilters() {
  search.value = ''
  selectedTags.value = []
  sort.value = 'newest'
  favOnly.value = false
  durMin.value = ''
  durMax.value = ''
  page.value = 1
  load()
}

function syncQuery() {
  const query: Record<string, string> = {}
  if (search.value) query.search = search.value
  if (selectedTags.value.length) query.tags = selectedTags.value.join(',')
  if (sort.value !== 'newest') query.sort = sort.value
  if (favOnly.value) query.fav = '1'
  if (durMin.value) query.dur_min = durMin.value
  if (durMax.value) query.dur_max = durMax.value
  if (page.value > 1) query.page = String(page.value)
  router.replace({ path: route.path, query })
}

// 离开页面时保存筛选状态到 sessionStorage（处理未提交表单就点进详情的情况）
onBeforeRouteLeave((to, _from, next) => {
  if (to.name === 'video-detail') {
    sessionStorage.setItem('mv-video-filter', JSON.stringify({
      search: search.value,
      selectedTags: selectedTags.value,
      sort: sort.value,
      favOnly: favOnly.value,
      durMin: durMin.value,
      durMax: durMax.value,
      page: page.value,
    }))
  }
  next()
})

onMounted(() => {
  const q = route.query
  const hasUrlFilter = !!(q.search || q.tags || q.page || q.sort || q.fav)

  if (q.search) search.value = String(q.search)
  if (q.tags) selectedTags.value = String(q.tags).split(',').filter(Boolean)
  if (q.sort) sort.value = String(q.sort)
  if (q.fav) favOnly.value = q.fav === '1'
  if (q.dur_min) durMin.value = String(q.dur_min)
  if (q.dur_max) durMax.value = String(q.dur_max)
  if (q.page) page.value = Number(q.page)

  // 如果 URL 没有筛选参数，尝试从 sessionStorage 恢复（导航回列表时）
  if (!hasUrlFilter) {
    try {
      const saved = sessionStorage.getItem('mv-video-filter')
      if (saved) {
        const s = JSON.parse(saved)
        if (s.search) search.value = s.search
        if (s.selectedTags?.length) selectedTags.value = s.selectedTags
        if (s.sort) sort.value = s.sort
        if (s.favOnly) favOnly.value = s.favOnly
        if (s.durMin) durMin.value = s.durMin
        if (s.durMax) durMax.value = s.durMax
        if (s.page > 1) page.value = s.page
        sessionStorage.removeItem('mv-video-filter')
      }
    } catch { /* ignore */ }
  }

  loadTags(); load()
})
</script>

<template>
  <div class="main">
    <div class="filter-bar">
      <div class="filter-row">
        <el-input
          v-model="search"
          class="f-search"
          placeholder="搜索文件名..."
          clearable
          @keyup.enter="applyFilters"
          @clear="applyFilters"
        />
        <TagFilterButton v-model="selectedTags" :allTags="allTags" />
        <el-select v-model="sort" class="f-sort" @change="applyFilters">
          <el-option label="最新" value="newest" />
          <el-option label="最早" value="oldest" />
          <el-option label="名称" value="name" />
          <el-option label="时长" value="duration" />
          <el-option label="大小" value="size" />
        </el-select>
        <el-button type="primary" @click="applyFilters">筛选</el-button>
        <el-button :type="vrOnly ? 'primary' : 'default'" @click="toggleVrFilter">VR</el-button>
        <el-button :type="favOnly ? 'primary' : 'default'" @click="toggleFavFilter">收藏</el-button>
        <el-button @click="router.push('/series?tab=video')">系列</el-button>
      </div>

      <!-- 时长 -->
      <div class="dur-row">
        <span class="dur-label">时长</span>
        <el-input v-model="durMin" class="f-dur" type="number" placeholder="最短(分)" />
        <span class="dur-sep">—</span>
        <el-input v-model="durMax" class="f-dur" type="number" placeholder="最长(分)" />
      </div>
    </div>

    <div class="results">
      <div class="results-header">共 {{ total }} 个视频</div>
      <div v-if="loading" class="skeleton-grid" aria-hidden="true">
        <div v-for="n in 8" :key="n" class="sk-card">
          <div class="sk-thumb"></div>
          <div class="sk-line"></div>
          <div class="sk-line short"></div>
        </div>
      </div>
      <ErrorState v-else-if="loadError" :message="loadError" @retry="load" />
      <el-empty v-else-if="!items.length" description="没有匹配的视频">
        <el-button @click="resetFilters">清空筛选</el-button>
      </el-empty>
      <div v-else class="video-grid">
        <RouterLink v-for="(v, i) in items" :key="v.id" :to="{ path: `/video/${v.id}`, query: route.query }" class="video-card" :style="{ animationDelay: `${Math.min(i, 5) * 0.03}s` }">
          <div class="vc-thumb">
            <img v-if="v.thumb_url" :src="v.thumb_url" :alt="v.filename" loading="lazy" />
            <svg v-else width="36" height="36" viewBox="0 0 24 24" class="vc-placeholder"><path d="M8 5.5v13l11-6.5L8 5.5z" fill="currentColor"/></svg>
            <div class="vc-badges">
              <span class="vc-badge-type">视频</span>
              <span class="vc-badge-dur" v-if="v.duration_str">{{ v.duration_str }}</span>
            </div>
          </div>
          <div class="vc-body">
            <div class="vc-tags" v-if="v.tags_list.length">
              <span
                v-for="t in v.tags_list.slice(0, 3)" :key="t"
                class="tag-mini"
                :style="{ borderColor: tagsStore.getColor(t), color: tagsStore.getColor(t) }"
              >{{ t }}</span>
            </div>
            <div class="vc-name" :title="v.filename">{{ v.filename }}</div>
            <div class="vc-meta">
              <span class="vc-meta-item">
                <svg width="11" height="11" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" fill="none"/><path d="M12 6v6l4 2" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
                <span class="val">{{ v.duration_str || '?' }}</span>
              </span>
              <span class="vc-meta-item"><span class="val">{{ v.size_mb }}</span></span>
            </div>
          </div>
        </RouterLink>
      </div>

      <el-pagination
        v-if="totalPages > 1"
        v-model:current-page="page"
        class="pager"
        background
        layout="prev, pager, next, jumper"
        :total="total"
        :page-size="50"
        @current-change="goPage"
      />
    </div>
  </div>
</template>

<style scoped>
.main { position: relative; z-index: 1; max-width: 1360px; margin: 0 auto; padding: 20px; }

.filter-bar {
  padding: 12px 0;
  position: sticky; top: 64px; z-index: 40;
  background: color-mix(in srgb, var(--bg) 92%, transparent);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  border-bottom: 1px solid var(--border);
}
.filter-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.f-search { width: 220px; }
.f-sort { width: 118px; }

/* 时长 */
.dur-row { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
.dur-label { font-size: 12px; color: var(--text-dim); }
.dur-sep { font-size: 12px; color: var(--text-muted); }
.f-dur { width: 96px; }

.results { margin-top: 20px; }
.results-header { margin-bottom: 12px; font-size: 13px; color: var(--text-dim); }

/* 骨架屏：加载时占位，避免列表从 0 撑开到满屏导致滚动位置跳动 */
.skeleton-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; }
.sk-card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; overflow: hidden; padding-bottom: 16px;
}
.sk-thumb { aspect-ratio: 16 / 9; background: color-mix(in srgb, var(--card) 55%, var(--bg)); }
.sk-line { height: 10px; margin: 14px 14px 0; border-radius: 4px; background: color-mix(in srgb, var(--card) 55%, var(--bg)); }
.sk-line.short { width: 45%; }
.sk-thumb, .sk-line { animation: skPulse 1.4s ease-in-out infinite; }
@keyframes skPulse { 0%, 100% { opacity: .5; } 50% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  .sk-thumb, .sk-line { animation: none; }
}

.video-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; }

.video-card {
  background: var(--card);
  backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
  border: 1px solid color-mix(in srgb, #fff 6%, var(--border));
  border-radius: 12px; overflow: hidden; text-decoration: none; color: inherit;
  transition: all .3s cubic-bezier(.22,.61,.36,1);
  animation: cardFadeUp .5s ease both;
}
.video-card:hover {
  transform: translateY(-2px);
  border-color: var(--border-hover);
  box-shadow: 0 12px 32px rgba(0,0,0,.45);
}

@keyframes cardFadeUp {
  from { opacity: 0; transform: translateY(16px); }
  to   { opacity: 1; transform: translateY(0); }
}

.vc-thumb {
  width: 100%; aspect-ratio: 16 / 9; height: auto; background: #0a0f1a;
  position: relative; display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.vc-thumb img { width: 100%; height: 100%; object-fit: cover; transition: transform .35s; }
.video-card:hover .vc-thumb img { transform: scale(1.05); }
.vc-placeholder { opacity: .25; color: var(--text-dim); }

.vc-badges { position: absolute; top: 12px; left: 14px; right: 14px; display: flex; justify-content: space-between; pointer-events: none; }
.vc-badge-type {
  font-size: 10px; padding: 3px 8px; border-radius: 4px; font-weight: 600;
  background: rgba(0,0,0,.7); color: var(--blue);
  backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px);
  border: 1px solid rgba(96,165,250,0.2);
}
.vc-badge-dur {
  font-size: 10px; padding: 3px 8px; border-radius: 4px; font-weight: 600;
  background: rgba(0,0,0,.75); color: #93c5fd;
}

.vc-body { padding: 12px 14px 14px; }
.vc-tags { display: flex; gap: 3px; flex-wrap: wrap; margin-bottom: 6px; }
.tag-mini {
  font-size: 10px; padding: 2px 7px; border-radius: 4px; border: 1px solid;
  white-space: nowrap; font-weight: 600;
}
.vc-name {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  font-weight: 700; color: var(--mv-font-color, #93c5fd); letter-spacing: .2px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-bottom: 6px;
  transition: color .25s;
}
.video-card:hover .vc-name { color: var(--mv-font-color, #bfdbfe); }
.vc-meta { display: flex; justify-content: space-between; align-items: center; }
.vc-meta-item {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 11px);
  color: var(--mv-font-color, var(--text-dim)); display: flex; align-items: center; gap: 3px;
}
.vc-meta-item .val {
  font-weight: 700; font-family: var(--mv-font, inherit);
  font-size: var(--mv-font-size, 12px); color: var(--mv-font-color, #b0c8e0);
}
.vc-badge-type, .vc-badge-dur {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 10px);
}
.tag-mini {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 10px);
  padding: 2px 7px; border-radius: 4px; border: 1px solid;
  white-space: nowrap; font-weight: 600;
}

.pager { justify-content: center; margin-top: 32px; }

@media (max-width: 640px) {
  .main { padding: 16px 12px; }
  .f-search { width: 100%; flex: 1 1 100%; }
  .f-sort { flex: 0 0 110px; }
  .video-grid, .skeleton-grid { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; }
}
</style>
