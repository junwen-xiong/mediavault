<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchSeriesDetail, type SeriesDetailItem } from '@/api/series'

const route = useRoute()
const router = useRouter()

const name = computed(() => decodeURIComponent(route.params.name as string))
const items = ref<SeriesDetailItem[]>([])

onMounted(async () => {
  try {
    const d = await fetchSeriesDetail(name.value, 'image')
    items.value = d.items || []
    document.title = `${name.value} — MediaVault`
  } catch { /* ignore */ }
})

function openEpisode(ep: SeriesDetailItem) {
  router.push(`/image/${ep.item_id}/gallery`)
}
</script>

<template>
  <div class="topbar">
    <div class="topbar-inner">
      <a @click="router.back()" class="back-link">← 系列</a>
      <span class="fn">{{ name }}</span>
      <span class="info">{{ items.length }} 集</span>
    </div>
  </div>

  <div class="grid">
    <div
      v-for="ep in items" :key="ep.item_id"
      class="ep-card"
      @click="openEpisode(ep)"
    >
      <div class="ep-thumb">
        <img v-if="ep.thumb" :src="ep.thumb" loading="lazy" />
        <span v-else class="no-thumb">▣</span>
      </div>
      <div class="ep-meta">
        <span class="ep-num">{{ ep.ep_num }}</span>
        <span class="ep-name">{{ ep.name }}</span>
      </div>
    </div>
  </div>

  <div v-if="!items.length" class="empty">暂无内容</div>
</template>

<style scoped>
.topbar {
  position: sticky; top: 0; z-index: 100;
  background: rgba(6,11,20,.95); backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border); padding: 0 20px;
}
.topbar-inner { display: flex; align-items: center; height: 48px; gap: 10px; }
.back-link { color: var(--amber); text-decoration: none; font-size: 13px; cursor: pointer; font-weight: 600; }
.fn { font-size: 14px; font-weight: 600; color: #f0c878; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.info { font-size: 11px; color: var(--text-muted); white-space: nowrap; }

.grid {
  max-width: 1200px; margin: 0 auto; padding: 20px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 14px;
}

.ep-card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 10px; overflow: hidden; cursor: pointer;
  transition: all .2s;
}
.ep-card:hover {
  border-color: rgba(233,160,64,0.4);
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(233,160,64,0.1);
}

.ep-thumb {
  width: 100%; height: 140px; background: #0a0f1a;
  display: flex; align-items: center; justify-content: center;
  overflow: hidden;
}
.ep-thumb img { width: 100%; height: 100%; object-fit: cover; }
.no-thumb { font-size: 36px; color: #1a2840; }

.ep-meta {
  padding: 10px 14px; display: flex; gap: 8px; align-items: center;
}
.ep-num {
  font-size: 11px; font-weight: 700; color: var(--amber);
  background: rgba(233,160,64,0.12);
  padding: 2px 8px; border-radius: 4px; white-space: nowrap;
}
.ep-name {
  font-size: 13px; color: var(--text); overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap;
}

.empty { text-align: center; padding: 60px; color: var(--text-muted); }
</style>
