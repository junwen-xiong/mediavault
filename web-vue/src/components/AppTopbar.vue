<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useThemeStore, type ThemeName, type BgName, PALETTE } from '@/stores/theme'

defineProps<{ currentPage?: string }>()
const route = useRoute()
const theme = useThemeStore()
const showPopup = ref(false)

const themeOptions: { key: ThemeName; label: string; color: string }[] = [
  { key: 'dark',   label: '暗夜黑', color: '#00b894' },
  { key: 'ocean',  label: '深海蓝', color: '#2dd4bf' },
  { key: 'forest', label: '墨绿',   color: '#4ade80' },
  { key: 'amber',  label: '暖棕',   color: '#fbbf24' },
  { key: 'light',  label: '浅灰',   color: '#0d9488' },
]
const bgOptions: { key: BgName; label: string }[] = [
  { key: 'none', label: '无' },
  { key: 'gradient', label: '渐变' },
  { key: 'dots', label: '网点' },
  { key: 'grid', label: '网格' },
]

function selectTheme(t: ThemeName) { theme.setTheme(t) }
function selectBg(b: BgName) { theme.setBg(b) }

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
        <button class="theme-btn" @click="showPopup = !showPopup" title="设置">🎨</button>
        <button class="theme-btn" @click="handleLogout" title="登出">⏻</button>
      </div>
    </div>

    <!-- 设置弹窗 -->
    <div v-if="showPopup" class="settings-popup">
      <!-- 配色方案 -->
      <h3>配色方案</h3>
      <div class="chip-row">
        <span
          v-for="t in themeOptions" :key="t.key"
          :class="['chip', { active: theme.theme === t.key }]"
          @click="selectTheme(t.key)"
        >
          <span class="chip-dot" :style="{ background: t.color }"></span>{{ t.label }}
        </span>
      </div>

      <!-- 强调色 — 预设 + 原生取色器 -->
      <h3>强调色</h3>
      <div class="palette-row">
        <button
          v-for="c in PALETTE.slice(0, 12)" :key="c"
          :class="['swatch', { active: theme.theme === 'custom' && theme.customAccent === c }]"
          :style="{ background: c }"
          @click="theme.setAccent(c)"
        ></button>
      </div>
      <label class="color-input-wrap">
        <input type="color" :value="theme.customAccent" @input="theme.setAccent(($event.target as HTMLInputElement).value)" />
        <span>自选</span>
      </label>

      <!-- 背景纹理 -->
      <h3>背景纹理</h3>
      <div class="chip-row">
        <span
          v-for="b in bgOptions" :key="b.key"
          :class="['chip', { active: theme.bg === b.key }]"
          @click="selectBg(b.key)"
        >{{ b.label }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.topbar {
  position: sticky; top: 0; z-index: 100;
  background: color-mix(in srgb, var(--surface) 88%, transparent);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  border-bottom: 1px solid color-mix(in srgb, var(--accent) 12%, var(--border));
  padding: 0 24px;
}
.topbar-inner {
  max-width: 1400px; margin: 0 auto;
  display: flex; align-items: center; justify-content: space-between;
  height: 52px;
}
.logo {
  font-size: 22px; letter-spacing: 1px;
  display: flex; align-items: center; gap: 8px;
  text-decoration: none;
  filter: drop-shadow(0 2px 4px rgba(0,0,0,0.5)) drop-shadow(0 0 24px rgba(180,160,220,0.3));
}
.dot { width: 7px; height: 7px; border-radius: 50%; background: #c0a8e0; box-shadow: 0 0 10px rgba(180,150,210,0.6); }
.topbar-nav { display: flex; gap: 4px; flex: 1; margin-left: 24px; }
.topbar-nav a {
  color: var(--text-dim); text-decoration: none;
  font-size: 13px; font-weight: 500; padding: 6px 14px; border-radius: 8px;
  transition: all .2s; display: flex; align-items: center; gap: 4px;
}
.topbar-nav a:hover { color: var(--text); background: color-mix(in srgb, var(--card) 60%, transparent); }
.topbar-nav a.active { color: var(--blue); background: rgba(96,165,250,0.1); }
.nav-icon { flex-shrink: 0; }
.topbar-actions { display: flex; gap: 4px; align-items: center; }

/* 弹窗 */
.settings-popup {
  position: fixed; top: 56px; right: 16px; z-index: 999;
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 16px;
  box-shadow: 0 8px 32px rgba(0,0,0,.5);
  width: 280px; max-height: 80vh; overflow-y: auto;
}
.settings-popup h3 { font-size: 13px; color: var(--text-dim); margin: 14px 0 8px; font-weight: 600; }
.settings-popup h3:first-child { margin-top: 0; }
.chip-row { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 5px 12px; border-radius: 14px; font-size: 11px;
  cursor: pointer; transition: all .15s;
  background: var(--card); color: var(--text-dim);
  border: 1px solid var(--border); user-select: none; white-space: nowrap;
}
.chip:hover { border-color: var(--border-hover); color: var(--text); }
.chip.active { background: var(--accent); color: #000; border-color: var(--accent); font-weight: 600; }
.chip-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

/* 色板 */
.palette-row { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; }
.swatch {
  width: 32px; height: 32px; border-radius: 8px;
  border: 2px solid transparent; cursor: pointer; transition: all .15s; padding: 0;
}
.swatch:hover { transform: scale(1.15); }
.swatch.active { border-color: #fff; box-shadow: 0 0 0 2px var(--accent); }
.color-input-wrap {
  display: inline-flex; align-items: center; gap: 6px;
  background: var(--card); border: 1px dashed var(--border-hover);
  border-radius: 14px; padding: 4px 12px 4px 4px;
  font-size: 11px; color: var(--text-dim); cursor: pointer;
}
.color-input-wrap input[type="color"] {
  width: 24px; height: 24px; border: none; border-radius: 6px;
  cursor: pointer; padding: 0; background: none;
}

.theme-btn {
  font-size: 16px; background: none; border: none; cursor: pointer;
  padding: 4px 6px; border-radius: var(--radius-sm);
  color: var(--text-dim); transition: all .2s; line-height: 1;
}
.theme-btn:hover { color: var(--text); background: var(--card); }
</style>
