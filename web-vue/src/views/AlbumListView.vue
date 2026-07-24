<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { fetchAlbums, type AlbumItem } from '@/api/album'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useFavStore } from '@/stores/fav'
import TagChip from '@/components/TagChip.vue'
import AlbumCard from '@/components/AlbumCard.vue'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()

const search = ref('')
const selectedTags = ref<string[]>([])
const sort = ref('newest')
const page = ref(1)
const total = ref(0)
const totalPages = ref(1)
const items = ref<AlbumItem[]>([])
const allTags = ref<TagInfo[]>([])
const tagSearch = ref('')
const filteredTags = ref<TagInfo[]>([])
const loading = ref(false)
const showTagPopup = ref(false)

async function load() {
  loading.value = true
  syncQuery()
  try {
    const params: Record<string, any> = { page: page.value, limit: 50, search: search.value, sort: sort.value }
    if (selectedTags.value.length) params.tags = selectedTags.value.join(',')
    const res = await fetchAlbums(params)
    total.value = res.total; items.value = res.items
    totalPages.value = Math.max(1, Math.ceil(res.total / res.page_size))
    favStore.loadFromItems(res.items)
  } catch { /* ignore */ }
  finally { loading.value = false }
}

async function loadTags() {
  try {
    allTags.value = await fetchTags()
    filteredTags.value = allTags.value.filter((t: TagInfo) => t.count > 0)
  } catch { /* ignore */ }
}

function filterTags() {
  const q = tagSearch.value.toLowerCase()
  filteredTags.value = allTags.value.filter((t: TagInfo) => t.count > 0 && (!q || t.name.toLowerCase().includes(q)))
}

function toggleTag(name: string) {
  const idx = selectedTags.value.indexOf(name)
  if (idx >= 0) selectedTags.value.splice(idx, 1)
  else selectedTags.value.push(name)
}

function clearTags() { selectedTags.value = [] }
function applyFilters() { page.value = 1; load() }
function goPage(p: number) { page.value = p; load(); window.scrollTo({ top: 0, behavior: 'smooth' }) }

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
  if (page.value > 1) query.page = String(page.value)
  router.replace({ path: route.path, query })
}

// 离开页面时保存筛选状态到 sessionStorage（处理未提交表单就点进详情的情况）
onBeforeRouteLeave((to, _from, next) => {
  if (to.name === 'album-detail' || to.name === 'album-gallery') {
    sessionStorage.setItem('mv-album-filter', JSON.stringify({
      search: search.value,
      selectedTags: selectedTags.value,
      sort: sort.value,
      page: page.value,
    }))
  }
  next()
})

onMounted(() => {
  const q = route.query
  const hasUrlFilter = !!(q.search || q.tags || q.page || q.sort)

  if (q.search) search.value = String(q.search)
  if (q.tags) selectedTags.value = String(q.tags).split(',').filter(Boolean)
  if (q.sort) sort.value = String(q.sort)
  if (q.page) page.value = Number(q.page)

  // 如果 URL 没有筛选参数，尝试从 sessionStorage 恢复
  if (!hasUrlFilter) {
    try {
      const saved = sessionStorage.getItem('mv-album-filter')
      if (saved) {
        const s = JSON.parse(saved)
        if (s.search) search.value = s.search
        if (s.selectedTags?.length) selectedTags.value = s.selectedTags
        if (s.sort) sort.value = s.sort
        if (s.page > 1) page.value = s.page
        sessionStorage.removeItem('mv-album-filter')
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
        <input v-model="search" type="text" placeholder="搜索图集名..." />
        <button type="button" class="tag-btn" @click="showTagPopup = !showTagPopup">
          🏷 标签<span v-if="selectedTags.length" class="badge">{{ selectedTags.length }}</span>
        </button>
        <select v-model="sort">
          <option value="newest">🕐 最新</option>
          <option value="name">📝 名称</option>
          <option value="count">📊 数量</option>
          <option value="size">📦 大小</option>
        </select>
        <button type="submit" class="filter-btn">筛选</button>
      </form>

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
          <TagChip name="✕ 清除标签" color="#e94560" @click="clearTags()" />
        </div>
      </div>
    </div>

    <div class="results">
      <div class="results-header">共 {{ total }} 个图集</div>
      <div v-if="loading" class="loading">加载中...</div>
      <div v-else class="album-grid">
        <AlbumCard v-for="a in items" :key="a.id" :album="a" />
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
  padding: 16px 0 18px; position: sticky; top: 52px; z-index: 50;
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

.results { margin-top: 20px; }
.results-header { margin-bottom: 12px; font-size: 13px; color: var(--text-dim); }
.loading { text-align: center; padding: 40px; color: var(--text-muted); }
.album-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 14px; }

.pagination { display: flex; justify-content: center; align-items: center; gap: 10px; margin-top: 32px; padding-bottom: 20px; }
.pagination button { background: var(--card); border: 1px solid var(--border); color: var(--text-dim); padding: 8px 16px; border-radius: 8px; font-size: 13px; cursor: pointer; }
.pagination button:hover:not(:disabled) { border-color: #ff4088; color: #ff4088; }
.pagination button:disabled { opacity: .4; cursor: default; }
.page-info { font-size: 13px; color: var(--text-dim); }
.pagination input { background: var(--card); border: 1px solid var(--border); color: var(--text); padding: 8px 6px; border-radius: 6px; font-size: 13px; text-align: center; }
</style>
