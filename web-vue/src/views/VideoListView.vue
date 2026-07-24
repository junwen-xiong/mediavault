<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { RouterLink, useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { fetchVideos, type VideoItem } from '@/api/video'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useFavStore } from '@/stores/fav'
import TagChip from '@/components/TagChip.vue'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()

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
const tagSearch = ref('')
const filteredTags = ref<TagInfo[]>([])
const loading = ref(false)
const showTagPopup = ref(false)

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
  } catch { /* ignore */ }
  finally { loading.value = false }
}

async function loadTags() {
  try {
    allTags.value = await fetchTags()
    filteredTags.value = allTags.value.filter(t => t.count > 0)
  } catch { /* ignore */ }
}

function filterTags() {
  const q = tagSearch.value.toLowerCase()
  filteredTags.value = allTags.value.filter(t => t.count > 0 && (!q || t.name.toLowerCase().includes(q)))
}

function toggleTag(name: string) {
  const idx = selectedTags.value.indexOf(name)
  if (idx >= 0) selectedTags.value.splice(idx, 1)
  else selectedTags.value.push(name)
}

function clearTags() { selectedTags.value = [] }
function applyFilters() { page.value = 1; load() }
function goPage(p: number) { page.value = p; load(); window.scrollTo({ top: 0, behavior: 'smooth' }) }
function toggleFavFilter() { favOnly.value = !favOnly.value; applyFilters() }

// 点击弹窗外关闭
function onClickOutside(e: MouseEvent) {
  const target = e.target as HTMLElement
  if (!target.closest('.tag-popup') && !target.closest('.tag-btn')) {
    showTagPopup.value = false
  }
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
  document.addEventListener('click', onClickOutside)
})

watch(tagSearch, filterTags)
</script>

<template>
  <div class="main">
    <div class="filter-bar">
      <form @submit.prevent="applyFilters">
        <input v-model="search" type="text" placeholder="搜索文件名..." />
        <!-- 标签按钮 -->
        <button type="button" class="tag-btn" @click="showTagPopup = !showTagPopup">
          🏷 标签<span v-if="selectedTags.length" class="badge">{{ selectedTags.length }}</span>
        </button>
        <select v-model="sort">
          <option value="newest">🕐 最新</option>
          <option value="oldest">📅 最早</option>
          <option value="name">📝 名称</option>
          <option value="duration">⏱ 时长</option>
          <option value="size">📦 大小</option>
        </select>
        <button type="submit" class="filter-btn">筛选</button>
        <button type="button" :class="['fav-btn', { on: favOnly }]" @click="toggleFavFilter">❤️ 收藏</button>
      </form>

      <!-- 标签弹窗 -->
      <div v-if="showTagPopup" class="tag-popup">
        <input v-model="tagSearch" type="text" placeholder="搜索标签..." class="tag-popup-search" />
        <div class="tag-popup-row">
          <TagChip
            v-for="t in filteredTags.slice(0, 60)" :key="t.name"
            :name="`${t.name} (${t.count})`"
            :color="t.color"
            :active="selectedTags.includes(t.name)"
            @click="toggleTag(t.name)"
          />
        </div>
        <div class="tag-popup-actions">
          <TagChip name="✕ 清除" color="#e94560" @click="clearTags()" />
        </div>
      </div>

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
      <div v-else class="video-grid">
        <RouterLink v-for="v in items" :key="v.id" :to="`/video/${v.id}`" class="video-card">
          <div class="vc-thumb">
            <img v-if="v.thumb_url" :src="v.thumb_url" :alt="v.filename" loading="lazy" />
            <svg v-else width="36" height="36" viewBox="0 0 24 24" class="vc-placeholder"><path d="M8 5.5v13l11-6.5L8 5.5z" fill="currentColor"/></svg>
            <span class="vc-dur" v-if="v.duration_str">{{ v.duration_str }}</span>
          </div>
          <div class="vc-info">
            <div class="vc-name" :title="v.filename">{{ v.filename }}</div>
            <div class="vc-meta">
              <span class="vc-size">{{ v.size_mb }}</span>
              <span class="vc-tags">
                <TagChip v-for="t in v.tags_list.slice(0, 2)" :key="t" :name="t" :color="'#93c5fd'" />
              </span>
            </div>
          </div>
        </RouterLink>
      </div>

      <div v-if="totalPages > 1" class="pagination">
        <button :disabled="page <= 1" @click="goPage(page - 1)">◀ 上一页</button>
        <span class="page-info">第 {{ page }}/{{ totalPages }} 页</span>
        <button :disabled="page >= totalPages" @click="goPage(page + 1)">下一页 ▶</button>
        <input v-model.number="page" type="number" :min="1" :max="totalPages" @keyup.enter="goPage(page)" style="width:50px" />
        <button @click="goPage(page)">GO</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.main { position: relative; z-index: 1; max-width: 1360px; margin: 0 auto; padding: 20px; }

.filter-bar {
  padding: 16px 0 18px;
  position: sticky; top: 52px; z-index: 50;
  background: color-mix(in srgb, var(--surface) 82%, transparent);
  backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid color-mix(in srgb, var(--border) 60%, transparent);
}
.filter-bar form { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.filter-bar input[type=text] {
  background: color-mix(in srgb, #0a1628 70%, transparent);
  border: 1px solid rgba(96,165,250,0.25); color: #bfdbfe;
  padding: 10px 16px; border-radius: 8px; font-size: 13px;
  outline: none; min-width: 160px; flex: 1; max-width: 260px;
}
.filter-bar input[type=text]:focus {
  border-color: var(--blue);
  box-shadow: 0 0 0 3px rgba(96,165,250,0.12), 0 0 24px rgba(96,165,250,0.08);
}
.filter-bar input[type=text]::placeholder { color: #5a7a9a; }
.filter-bar select {
  background: color-mix(in srgb, #1a1008 70%, transparent);
  border: 1px solid rgba(233,160,64,0.25); color: #f0c878;
  padding: 10px 14px; border-radius: 8px; font-size: 13px;
  outline: none; cursor: pointer;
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

.tag-btn {
  background: var(--card); border: 1px solid var(--border);
  color: var(--text-dim); padding: 10px 16px; border-radius: 8px;
  font-size: 13px; cursor: pointer; transition: all .2s;
  white-space: nowrap; flex-shrink: 0; display: inline-flex;
  align-items: center; gap: 6px;
}
.tag-btn:hover { border-color: #a855f7; color: #c4a8f0; }
.tag-btn:has(.badge) { border-color: #a855f7; color: #d8c8f8; }
.tag-btn .badge {
  background: #a855f7; color: #fff;
  font-size: 11px; min-width: 18px; height: 18px; line-height: 18px;
  padding: 0 6px; border-radius: 9px; font-weight: 600; text-align: center;
}

.tag-popup {
  position: absolute; top: 100%; left: 0; right: 0; z-index: 60;
  background: var(--surface); border: 1px solid rgba(168,85,247,0.2);
  border-radius: 12px; padding: 14px; margin-top: 10px;
  box-shadow: 0 8px 32px rgba(0,0,0,.5);
  backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px);
}
.tag-popup-search {
  width: 100%; margin-bottom: 10px;
  background: var(--card); border: 1px solid var(--border);
  color: var(--text); padding: 8px 12px; border-radius: 8px;
  font-size: 13px; outline: none; max-width: none !important;
}
.tag-popup-search:focus { border-color: #a855f7; }
.tag-popup-row { display: flex; gap: 4px; flex-wrap: wrap; }
.tag-popup-actions { margin-top: 10px; }

/* 时长 */
.dur-row { display: flex; gap: 6px; align-items: center; margin-top: 8px; }
.dur-row input {
  width: 100px; background: var(--card); border: 1px solid var(--border);
  color: var(--text); padding: 6px 10px; border-radius: 6px; font-size: 12px;
}
.dur-row span { color: var(--text-muted); font-size: 12px; }

.fav-btn {
  background: var(--card); border: 1px solid var(--border);
  color: var(--text-dim); padding: 10px 16px; border-radius: 8px;
  font-size: 13px; cursor: pointer; transition: all .2s;
}
.fav-btn.on { background: rgba(233,69,96,0.2); border-color: var(--red); color: var(--red); }

.results { margin-top: 20px; }
.results-header { margin-bottom: 12px; font-size: 13px; color: var(--text-dim); }
.loading { text-align: center; padding: 40px; color: var(--text-muted); }

.video-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 14px; }
.video-card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; overflow: hidden; text-decoration: none; color: inherit;
  transition: all .25s;
}
.video-card:hover { transform: translateY(-3px); border-color: var(--blue); box-shadow: 0 12px 32px rgba(0,0,0,.4), 0 0 24px rgba(96,165,250,0.12); }
.vc-thumb { width: 100%; height: 0; padding-bottom: 56.25%; background: #0a0f1a; position: relative; display: flex; align-items: center; justify-content: center; }
.vc-thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.vc-placeholder { color: var(--blue); opacity: .3; }
.vc-dur { position: absolute; bottom: 6px; right: 6px; background: rgba(0,0,0,.75); color: #93c5fd; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600; }
.vc-info { padding: 10px 12px 12px; }
.vc-name { font-size: 12px; font-weight: 600; color: #93c5fd; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vc-meta { display: flex; gap: 8px; align-items: center; margin-top: 4px; }
.vc-size { font-size: 10px; color: var(--text-muted); }
.vc-tags { display: flex; gap: 3px; overflow: hidden; }

.pagination { display: flex; justify-content: center; align-items: center; gap: 10px; margin-top: 32px; padding-bottom: 20px; }
.pagination button { background: var(--card); border: 1px solid var(--border); color: var(--text-dim); padding: 8px 16px; border-radius: 8px; font-size: 13px; cursor: pointer; }
.pagination button:hover:not(:disabled) { border-color: #ff4088; color: #ff4088; }
.pagination button:disabled { opacity: .4; cursor: default; }
.page-info { font-size: 13px; color: var(--text-dim); }
.pagination input { background: var(--card); border: 1px solid var(--border); color: var(--text); padding: 8px 6px; border-radius: 6px; font-size: 13px; text-align: center; }
</style>
