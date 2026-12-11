<script setup lang="ts">
import { ref, watch, onMounted } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { fetchSeries, type SeriesInfo } from '@/api/series'
import ErrorState from '@ui/components/ErrorState.vue'

const route = useRoute()
const series = ref<SeriesInfo[]>([])
const tab = ref<'all' | 'video' | 'image'>('all')
const loading = ref(false)
const loadError = ref('')

async function load() {
  loading.value = true
  try {
    const type = tab.value === 'all' ? undefined : tab.value
    series.value = await fetchSeries(type)
    loadError.value = ''
  } catch {
    loadError.value = '系列列表加载失败，请检查后端服务或网络'
  }
  finally { loading.value = false }
}

onMounted(() => {
  // 从 URL 读取初始 tab（由列表页 RouterLink 传入）
  const t = route.query.tab
  if (t === 'video' || t === 'image') tab.value = t
  load()
})
watch(tab, () => load())
</script>

<template>
  <div class="main">
    <div class="tabs">
      <button :class="{ active: tab === 'all' }" @click="tab = 'all'">全部</button>
      <button :class="{ active: tab === 'video' }" @click="tab = 'video'">视频</button>
      <button :class="{ active: tab === 'image' }" @click="tab = 'image'">图集</button>
    </div>

    <div v-if="loading" class="loading">加载中...</div>
    <ErrorState v-else-if="loadError" :message="loadError" @retry="load" />
    <div v-else class="series-grid">
      <RouterLink
        v-for="s in series" :key="s.name"
        :to="`/series/${encodeURIComponent(s.name)}`"
        class="series-card"
      >
        <div class="sc-thumbs">
          <div v-for="t in (s.thumbs || []).slice(0, 4)" :key="t" class="sc-thumb-cell">
            <img v-if="t" :src="t" loading="lazy" />
          </div>
        </div>
        <div class="sc-info">
          <div class="sc-name">{{ s.name }}</div>
          <div class="sc-counts">
            <span v-if="s.video_count">{{ s.video_count }} 视频</span>
            <span v-if="s.image_count">{{ s.image_count }} 图集</span>
          </div>
        </div>
      </RouterLink>
    </div>

    <div v-if="!series.length" class="empty">暂无系列</div>
  </div>
</template>

<style scoped>
.main { position: relative; z-index: 1; max-width: 1400px; margin: 0 auto; padding: 20px; }
.tabs { display: flex; gap: 8px; margin-bottom: 20px; }
.tabs button {
  background: var(--card); border: 1px solid var(--border);
  color: var(--text-dim); padding: 8px 20px; border-radius: 8px;
  font-size: 13px; cursor: pointer; transition: all .2s;
}
.tabs button:hover { border-color: #a855f7; color: var(--text); }
.tabs button.active { background: rgba(168,85,247,0.15); color: #c084fc; border-color: #a855f7; }
.series-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }
.series-card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; overflow: hidden; text-decoration: none;
  transition: all .25s;
}
.series-card:hover { border-color: #a855f7; transform: translateY(-2px); box-shadow: 0 8px 24px rgba(168,85,247,0.1); }
.sc-thumbs { display: grid; grid-template-columns: 1fr 1fr; gap: 2px; height: 160px; background: #0a0f1a; }
.sc-thumb-cell { display: flex; align-items: center; justify-content: center; overflow: hidden; }
.sc-thumb-cell img { width: 100%; height: 100%; object-fit: cover; }
.sc-info { padding: 14px 16px; }
.sc-name { font-size: 14px; font-weight: 600; color: var(--text); margin-bottom: 4px; }
.sc-counts { display: flex; gap: 12px; }
.sc-counts span { font-size: 11px; color: var(--text-muted); }
.loading { text-align: center; padding: 40px; color: var(--text-muted); }
.empty { text-align: center; padding: 60px; color: var(--text-muted); }
</style>
