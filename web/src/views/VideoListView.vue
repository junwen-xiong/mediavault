<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { RouterLink, useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { fetchVideos, type VideoItem } from '@/api/video'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useFavStore } from '@/stores/fav'
import { useTagsStore } from '@/stores/tags'
import TagFilterButton from '@/components/TagFilterButton.vue'
import ErrorState from '@/components/ErrorState.vue'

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
      <form @submit.prevent="applyFilters">
        <input v-model="search" type="text" placeholder="搜索文件名..." />
        <TagFilterButton v-model="selectedTags" :allTags="allTags" />
        <select v-model="sort">
          <option value="newest">🕐 最新</option>
          <option value="oldest">📅 最早</option>
          <option value="name">📝 名称</option>
          <option value="duration">⏱ 时长</option>
          <option value="size">📦 大小</option>
        </select>
        <button type="submit" class="filter-btn">筛选</button>
        <button type="button" :class="['vr-btn', { on: vrOnly }]" @click="toggleVrFilter">🔮 VR</button>
        <button type="button" :class="['fav-btn', { on: favOnly }]" @click="toggleFavFilter">❤️ 收藏</button>
        <RouterLink to="/series?tab=video" class="series-btn">📺 系列</RouterLink>
      </form>

      <!-- 时长 -->
      <div class="dur-row">
        <input v-model="durMin" type="number" placeholder="最短(分)" min="0" step="1" />
        <span>—</span>
        <input v-model="durMax" type="number" placeholder="最长(分)" min="0" step="1" />
      </div>
    </div>

    <div class="results">
      <div class="results-header">共 {{ total }} 个视频</div>
      <div v-if="loading" class="loading">加载中...</div>
      <ErrorState v-else-if="loadError" :message="loadError" @retry="load" />
      <div v-else-if="!items.length" class="loading">没有匹配的视频</div>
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

      <div v-if="totalPages > 1" class="pagination">
        <button :disabled="page <= 1" @click="goPage(page - 1)">◀ 上一页</button>
        <span class="page-info">第 {{ page }}/{{ totalPages }} 页</span>
        <button :disabled="page >= totalPages" @click="goPage(page + 1)">下一页 ▶</button>
        <input v-model.number="page" type="number" :min="1" :max="totalPages" @keyup.enter="goPage(page)" />
        <button @click="goPage(page)">GO</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.main { position: relative; z-index: 1; max-width: 1360px; margin: 0 auto; padding: 20px; }

.filter-bar {
  padding: 16px 0 18px;
  position: sticky; top: 64px; z-index: 40;
  background: rgba(11, 17, 32, 0.92);
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.filter-bar form { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.filter-bar input[type=text] {
  background: color-mix(in srgb, #0a1628 70%, transparent);
  border: 1px solid rgba(96,165,250,0.25); color: #bfdbfe;
  padding: 10px 16px; border-radius: 8px; font-size: 13px;
  outline: none; min-width: 160px; flex: 1; max-width: 260px;
  transition: all .25s;
}
.filter-bar input[type=text]:focus {
  border-color: #60a5fa;
  background: rgba(30,60,120,0.3);
  box-shadow: 0 0 0 3px rgba(96,165,250,0.12), 0 0 24px rgba(96,165,250,0.08);
}
.filter-bar input[type=text]::placeholder { color: #5a7a9a; }
.filter-bar select {
  background: color-mix(in srgb, #1a1008 70%, transparent);
  border: 1px solid rgba(233,160,64,0.25); color: #f0c878;
  padding: 10px 14px; border-radius: 8px; font-size: 13px;
  outline: none; cursor: pointer; transition: all .25s;
  color-scheme: dark;
}
.filter-bar select:focus {
  border-color: #e9a040;
  box-shadow: 0 0 0 3px rgba(233,160,64,0.12), 0 0 20px rgba(233,160,64,0.08);
}
.filter-bar select option { background: #1a1008; color: #e8d8c0; }
.filter-btn {
  background: linear-gradient(135deg, rgba(255,64,136,0.4), rgba(200,40,100,0.3));
  border: 1px solid rgba(255,64,136,0.5); color: #fff;
  padding: 10px 20px; border-radius: 8px; font-size: 13px;
  font-weight: 600; cursor: pointer; transition: all .25s;
}
.filter-btn:hover {
  background: linear-gradient(135deg, rgba(255,64,136,0.6), rgba(220,60,120,0.45));
  box-shadow: 0 0 28px rgba(255,64,136,0.25); transform: translateY(-1px);
}

/* 时长 */
.dur-row { display: flex; gap: 6px; align-items: center; margin-top: 8px; }
.dur-row input {
  width: 100px;
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
  color: var(--mv-font-color, var(--text)); padding: 6px 10px; border-radius: 6px;
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 12px);
  transition: all .25s; outline: none;
}
.dur-row input:focus { border-color: #60a5fa; }
.dur-row span { color: var(--mv-font-color, var(--text-muted)); font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 12px); }

.vr-btn {
  background: color-mix(in srgb, #1a1028 60%, transparent);
  border: 1px solid rgba(192,132,252,0.2); color: #c0a0e0;
  padding: 10px 16px; border-radius: 8px; font-size: 13px;
  cursor: pointer; transition: all .25s; white-space: nowrap;
}
.vr-btn:hover { border-color: rgba(192,132,252,0.5); color: #d0b8f8; }
.vr-btn.on {
  background: rgba(192,132,252,0.18); border-color: #c084fc; color: #d4b8ff;
  box-shadow: 0 0 16px rgba(192,132,252,0.25);
}

.fav-btn {
  background: color-mix(in srgb, #1a0810 60%, transparent);
  border: 1px solid rgba(233,69,96,0.2); color: #d090a0;
  padding: 10px 16px; border-radius: 8px; font-size: 13px;
  cursor: pointer; transition: all .25s;
}
.fav-btn:hover { border-color: rgba(233,69,96,0.5); color: #f0a0b0; }
.fav-btn.on {
  background: rgba(233,69,96,0.18); border-color: #e94560; color: #f08090;
  box-shadow: 0 0 16px rgba(233,69,96,0.2);
}

.series-btn {
  background: color-mix(in srgb, #1a1028 60%, transparent);
  border: 1px solid rgba(168,85,247,0.2); color: #c0a8e0;
  padding: 10px 16px; border-radius: 8px; font-size: 13px;
  text-decoration: none; cursor: pointer; transition: all .25s;
  display: inline-flex; align-items: center; white-space: nowrap;
}
.series-btn:hover {
  background: rgba(168,85,247,0.15); border-color: #a855f7; color: #d8c8f8;
}

.results { margin-top: 20px; }
.results-header { margin-bottom: 12px; font-size: 13px; color: var(--text-dim); }
.loading { text-align: center; padding: 40px; color: var(--text-muted); }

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
  transform: translateY(-4px);
  border-color: var(--blue);
  box-shadow: 0 16px 48px rgba(0,0,0,.5), 0 0 40px rgba(96,165,250,0.12);
}

@keyframes cardFadeUp {
  from { opacity: 0; transform: translateY(16px); }
  to   { opacity: 1; transform: translateY(0); }
}

.vc-thumb {
  width: 100%; height: 156px; background: #0a0f1a;
  position: relative; display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.vc-thumb img { width: 100%; height: 100%; object-fit: cover; transition: transform .35s; }
.video-card:hover .vc-thumb img { transform: scale(1.05); }
.vc-placeholder { opacity: .25; color: var(--text-dim); }

.vc-badges { position: absolute; top: 8px; left: 8px; right: 8px; display: flex; justify-content: space-between; pointer-events: none; }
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

.pagination {
  display: flex; justify-content: center; align-items: center; gap: 10px;
  margin-top: 32px; padding: 14px 20px;
  background: color-mix(in srgb, var(--surface) 78%, transparent);
  backdrop-filter: blur(16px) saturate(140%);
  -webkit-backdrop-filter: blur(16px) saturate(140%);
  border: 1px solid color-mix(in srgb, #fff 5%, var(--border) 60%);
  border-radius: 12px;
  max-width: 600px; margin-left: auto; margin-right: auto;
}
.pagination button {
  background: var(--card); border: 1px solid var(--border);
  color: var(--text-dim); padding: 8px 16px; border-radius: 8px;
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  cursor: pointer; transition: all .2s;
}
.pagination button:hover:not(:disabled) { border-color: #ff4088; color: #ff4088; }
.pagination button:disabled { opacity: .4; cursor: default; }
.page-info {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  color: var(--mv-font-color, var(--text-dim));
}
.pagination input {
  background: var(--card); border: 1px solid var(--border);
  color: var(--mv-font-color, var(--text)); padding: 8px 6px; border-radius: 6px;
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  text-align: center; width: 50px; outline: none; transition: border .2s;
}
.pagination input:focus { border-color: #ff4088; }
</style>
