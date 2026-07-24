<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { fetchAlbums, type AlbumItem } from '@/api/album'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useFavStore } from '@/stores/fav'
import { useTagsStore } from '@/stores/tags'
import TagFilterButton from '@/components/TagFilterButton.vue'
import AlbumCard from '@/components/AlbumCard.vue'

const route = useRoute()
const router = useRouter()
const favStore = useFavStore()
const tagsStore = useTagsStore()

const search = ref('')
const selectedTags = ref<string[]>([])
const sort = ref('newest')
const page = ref(1)
const total = ref(0)
const totalPages = ref(1)
const items = ref<AlbumItem[]>([])
const allTags = ref<TagInfo[]>([])
const loading = ref(false)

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
    const tags = await fetchTags()
    allTags.value = tags
    tagsStore.hydrate(tags)  // 同步填充标签颜色表
  } catch { /* ignore */ }
}
function applyFilters() { page.value = 1; load() }
function goPage(p: number) { page.value = p; load(); window.scrollTo({ top: 0, behavior: 'smooth' }) }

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
})
</script>

<template>
  <div class="main">
    <div class="filter-bar">
      <form @submit.prevent="applyFilters">
        <input v-model="search" type="text" placeholder="搜索图集名..." />
        <TagFilterButton v-model="selectedTags" :allTags="allTags" />
        <select v-model="sort">
          <option value="newest">🕐 最新</option>
          <option value="name">📝 名称</option>
          <option value="count">📊 数量</option>
          <option value="size">📦 大小</option>
        </select>
        <button type="submit" class="filter-btn">筛选</button>
        <RouterLink to="/series" class="series-btn">📺 系列</RouterLink>
      </form>
    </div>

    <div class="results">
      <div class="results-header">共 {{ total }} 个图集</div>
      <div v-if="loading" class="loading">加载中...</div>
      <div v-else class="album-grid">
        <AlbumCard v-for="(a, i) in items" :key="a.id" :album="a" :index="i" />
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
  padding: 16px 0 18px; position: sticky; top: 52px; z-index: 50;
  background: color-mix(in srgb, var(--surface) 78%, transparent);
  backdrop-filter: blur(16px) saturate(140%);
  -webkit-backdrop-filter: blur(16px) saturate(140%);
  border-bottom: 1px solid color-mix(in srgb, #fff 5%, var(--border) 60%);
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
  border-color: #60a5fa; background: rgba(30,60,120,0.3);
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
.album-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; }

.pagination {
  display: flex; justify-content: center; align-items: center; gap: 10px;
  margin-top: 32px; padding: 14px 20px;
  background: color-mix(in srgb, var(--surface) 78%, transparent);
  backdrop-filter: blur(16px) saturate(140%);
  -webkit-backdrop-filter: blur(16px) saturate(140%);
  border: 1px solid color-mix(in srgb, #fff 5%, var(--border) 60%);
  border-radius: 12px;
  position: fixed; bottom: 12px; left: 50%; transform: translateX(-50%); z-index: 40; width: fit-content;
}
.pagination button {
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
  color: var(--text-dim); padding: 8px 16px; border-radius: 8px;
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  cursor: pointer; transition: all .2s;
}
.pagination button:hover:not(:disabled) { border-color: #ff4088; color: #ff4088; background: rgba(255,64,136,0.08); }
.pagination button:disabled { opacity: .4; cursor: default; }
.page-info {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  color: var(--mv-font-color, var(--text-dim));
}
.pagination input {
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
  color: var(--mv-font-color, var(--text)); padding: 8px 6px; border-radius: 6px;
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  text-align: center; width: 50px; outline: none; transition: border .2s;
}
.pagination input:focus { border-color: #ff4088; }
</style>
