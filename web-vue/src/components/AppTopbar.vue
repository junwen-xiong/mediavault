<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import SettingsModal from './SettingsModal.vue'

defineProps<{ currentPage?: string }>()
const route = useRoute()
const showSettings = ref(false)

function isActive(path: string) { return route.path.startsWith(path) }
function handleLogout() {
  localStorage.removeItem('mv_authed')
  document.cookie = 'mv_token=; Max-Age=0; path=/'
  window.location.href = '/app/login'
}
</script>

<template>
  <div class="topbar">
    <div class="topbar-inner">
      <RouterLink to="/" class="logo">
        <span class="dot"></span>MediaVault
      </RouterLink>
      <nav class="topbar-nav">
        <RouterLink to="/video" :class="{ active: isActive('/video') }">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" class="nav-icon"><path d="M8 5.5v13l11-6.5L8 5.5z"/></svg>
          视频
        </RouterLink>
        <RouterLink to="/image" :class="{ active: isActive('/image') }">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" class="nav-icon"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
          图集
        </RouterLink>
        <RouterLink to="/series" :class="{ active: isActive('/series') }">
          系列
        </RouterLink>
      </nav>
      <div class="topbar-actions">
        <button class="theme-btn" @click="showSettings = true" title="设置">⚙</button>
        <button class="theme-btn" @click="handleLogout" title="登出">⏻</button>
      </div>
    </div>
  </div>

  <SettingsModal v-if="showSettings" @close="showSettings = false" />
</template>

<style scoped>
.topbar {
  position: sticky; top: 0; z-index: 100;
  background: color-mix(in srgb, var(--surface) 88%, transparent);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  border-bottom: 1px solid color-mix(in srgb, var(--accent) 12%, var(--border));
  padding: 0 24px;
}
.topbar-inner { max-width: 1400px; margin: 0 auto; display: flex; align-items: center; justify-content: space-between; height: 52px; }
.logo {
  font-size: 22px; letter-spacing: 1px; display: flex; align-items: center; gap: 8px;
  text-decoration: none;
  filter: drop-shadow(0 2px 4px rgba(0,0,0,0.5)) drop-shadow(0 0 24px rgba(180,160,220,0.3));
}
.dot { width: 7px; height: 7px; border-radius: 50%; background: #c0a8e0; box-shadow: 0 0 10px rgba(180,150,210,0.6); }
.topbar-nav { display: flex; gap: 4px; flex: 1; margin-left: 24px; }
.topbar-nav a { color: var(--text-dim); text-decoration: none; font-size: 13px; font-weight: 500; padding: 6px 14px; border-radius: 8px; transition: all .2s; display: flex; align-items: center; gap: 4px; }
.topbar-nav a:hover { color: var(--text); background: color-mix(in srgb, var(--card) 60%, transparent); }
.topbar-nav a.active { color: var(--blue); background: rgba(96,165,250,0.1); }
.nav-icon { flex-shrink: 0; }
.topbar-actions { display: flex; gap: 4px; align-items: center; }
.theme-btn { font-size: 16px; background: none; border: none; cursor: pointer; padding: 4px 6px; border-radius: var(--radius-sm); color: var(--text-dim); transition: all .2s; }
.theme-btn:hover { color: var(--text); background: var(--card); }
</style>
