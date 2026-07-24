<script setup lang="ts">
import type { AlbumItem } from '@/api/album'
import { RouterLink } from 'vue-router'
import { useTagsStore } from '@/stores/tags'

defineProps<{ album: AlbumItem; index?: number }>()
const tagsStore = useTagsStore()
</script>

<template>
  <RouterLink :to="`/image/${album.id}`" class="album-card" :style="{ animationDelay: `${Math.min(index ?? 0, 5) * 0.03}s` }">
    <div class="ac-thumb">
      <img v-if="album.has_cover" :src="album.thumb_url" :alt="album.name" loading="lazy" />
      <svg v-else width="28" height="28" viewBox="0 0 24 24" class="ac-placeholder">
        <rect x="3" y="3" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="14" y="3" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="3" y="14" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="14" y="14" width="7" height="7" rx="1.5" fill="currentColor"/>
      </svg>
      <div class="ac-badges">
        <span class="ac-badge-type">图集</span>
        <span class="ac-badge-count">{{ album.image_count }} 张</span>
      </div>
    </div>
    <div class="ac-body">
      <div class="ac-tags" v-if="album.tags_list.length">
        <span
          v-for="t in album.tags_list.slice(0, 3)" :key="t"
          class="tag-mini"
          :style="{ borderColor: tagsStore.getColor(t), color: tagsStore.getColor(t) }"
        >{{ t }}</span>
      </div>
      <div class="ac-name" :title="album.name">{{ album.name }}</div>
      <div class="ac-meta">
        <span class="ac-meta-item"><span class="val">{{ album.image_count }} 张</span></span>
        <span class="ac-meta-item"><span class="val">{{ album.size_mb }}</span></span>
      </div>
    </div>
  </RouterLink>
</template>

<style scoped>
.album-card {
  background: var(--card);
  backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
  border: 1px solid color-mix(in srgb, #fff 6%, var(--border));
  border-radius: 12px; overflow: hidden; text-decoration: none; color: inherit;
  transition: all .3s cubic-bezier(.22,.61,.36,1);
  animation: cardFadeUp .5s ease both;
  display: block;
}
.album-card:hover {
  transform: translateY(-4px);
  border-color: var(--amber);
  box-shadow: 0 16px 48px rgba(0,0,0,.5), 0 0 40px rgba(233,160,64,0.12);
}

@keyframes cardFadeUp {
  from { opacity: 0; transform: translateY(16px); }
  to   { opacity: 1; transform: translateY(0); }
}

.ac-thumb {
  width: 100%; height: 156px; background: #0a0f1a;
  position: relative; display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.ac-thumb img { width: 100%; height: 100%; object-fit: cover; transition: transform .35s; }
.album-card:hover .ac-thumb img { transform: scale(1.05); }
.ac-placeholder { opacity: .25; color: var(--text-dim); }

.ac-badges { position: absolute; top: 8px; left: 8px; right: 8px; display: flex; justify-content: space-between; pointer-events: none; }
.ac-badge-type {
  font-size: 10px; padding: 3px 8px; border-radius: 4px; font-weight: 600;
  background: rgba(0,0,0,.7); color: var(--amber);
  backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px);
  border: 1px solid rgba(233,160,64,0.2);
}
.ac-badge-count {
  font-size: 10px; padding: 3px 8px; border-radius: 4px; font-weight: 600;
  background: rgba(0,0,0,.75); color: #f0c878;
}

.ac-body { padding: 12px 14px 14px; }
.ac-tags { display: flex; gap: 3px; flex-wrap: wrap; margin-bottom: 6px; }
.tag-mini {
  font-size: 10px; padding: 2px 7px; border-radius: 4px; border: 1px solid;
  white-space: nowrap; font-weight: 600;
}
.ac-name {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px);
  font-weight: 700; color: var(--mv-font-color, #f0b860); letter-spacing: .2px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-bottom: 6px;
  transition: color .25s;
}
.album-card:hover .ac-name { color: var(--mv-font-color, #f5cc80); }
.ac-meta { display: flex; justify-content: space-between; align-items: center; }
.ac-meta-item {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 11px);
  color: var(--mv-font-color, var(--text-dim)); display: flex; align-items: center; gap: 3px;
}
.ac-meta-item .val {
  font-weight: 700; font-family: var(--mv-font, inherit);
  font-size: var(--mv-font-size, 12px); color: var(--mv-font-color, #c0a870);
}
.ac-badge-type, .ac-badge-count {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 10px);
}
.ac-body .tag-mini {
  font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 10px);
  padding: 2px 7px; border-radius: 4px; border: 1px solid;
  white-space: nowrap; font-weight: 600;
}
</style>
