<script setup lang="ts">
import type { AlbumItem } from '@/api/album'
import { RouterLink } from 'vue-router'

defineProps<{ album: AlbumItem }>()
</script>

<template>
  <RouterLink :to="`/image/${album.id}`" class="album-card">
    <div class="ac-thumb">
      <img v-if="album.has_cover" :src="album.thumb_url" :alt="album.name" loading="lazy" />
      <svg v-else width="28" height="28" viewBox="0 0 24 24" class="ac-placeholder">
        <rect x="3" y="3" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="14" y="3" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="3" y="14" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="14" y="14" width="7" height="7" rx="1.5" fill="currentColor"/>
      </svg>
    </div>
    <div class="ac-info">
      <div class="ac-name" :title="album.name">{{ album.name }}</div>
      <div class="ac-meta">{{ album.image_count }} 张</div>
    </div>
  </RouterLink>
</template>

<style scoped>
.album-card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; overflow: hidden;
  text-decoration: none; color: inherit;
  transition: all .25s;
  display: block;
}
.album-card:hover {
  transform: translateY(-3px);
  border-color: var(--amber);
  box-shadow: 0 12px 32px rgba(0,0,0,.4), 0 0 24px rgba(233,160,64,0.12);
}
.ac-thumb {
  width: 100%; height: 0; padding-bottom: 56.25%;
  background: #0a0f1a; position: relative;
  display: flex; align-items: center; justify-content: center;
  overflow: hidden;
}
.ac-thumb img {
  position: absolute; inset: 0;
  width: 100%; height: 100%; object-fit: cover;
}
.ac-placeholder { color: var(--amber); opacity: .3; }
.ac-info { padding: 9px 10px 10px; }
.ac-name {
  font-size: 11px; font-weight: 600;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  color: #f0b860;
}
.ac-meta { font-size: 10px; color: #a08050; margin-top: 3px; }
</style>
