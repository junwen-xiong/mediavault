<script setup lang="ts">
import { ref } from 'vue'
import { useThemeStore, PALETTE, type ThemeName, type BgName } from '@/stores/theme'
import { useSettingsStore } from '@/stores/settings'

const emit = defineEmits<{ close: [] }>()
const theme = useThemeStore()
const settings = useSettingsStore()
const tab = ref<'theme' | 'playback'>('theme')

const themes: { key: ThemeName; label: string; color: string }[] = [
  { key: 'dark', label: '暗夜黑', color: '#00b894' },
  { key: 'ocean', label: '深海蓝', color: '#2dd4bf' },
  { key: 'forest', label: '墨绿', color: '#4ade80' },
  { key: 'amber', label: '暖棕', color: '#fbbf24' },
  { key: 'light', label: '浅灰', color: '#0d9488' },
]
const bgs: { key: BgName; label: string }[] = [
  { key: 'none', label: '纯色' },
  { key: 'gradient', label: '渐变' },
  { key: 'dots', label: '网点' },
  { key: 'grid', label: '网格' },
]

function handleOverlay(e: MouseEvent) {
  if (e.target === e.currentTarget) emit('close')
}
</script>

<template>
  <div class="overlay" @click="handleOverlay">
    <div class="modal">
      <div class="modal-header">
        <h2>⚙ 设置</h2>
        <button class="close-btn" @click="emit('close')">✕</button>
      </div>

      <div class="tabs">
        <button :class="{ active: tab === 'theme' }" @click="tab = 'theme'">🎨 皮肤</button>
        <button :class="{ active: tab === 'playback' }" @click="tab = 'playback'">▶ 播放</button>
      </div>

      <!-- 皮肤设置 -->
      <div v-show="tab === 'theme'" class="tab-body">
        <h3>配色方案</h3>
        <div class="chip-row">
          <span v-for="t in themes" :key="t.key" :class="['chip', { active: theme.theme === t.key }]" @click="theme.setTheme(t.key)">
            <span class="dot" :style="{ background: t.color }"></span>{{ t.label }}
          </span>
        </div>

        <h3>强调色</h3>
        <div class="palette">
          <button v-for="c in PALETTE.slice(0, 12)" :key="c" :class="['swatch', { active: theme.theme === 'custom' && theme.customAccent === c }]" :style="{ background: c }" @click="theme.setAccent(c)"></button>
          <label class="swatch picker" :style="{ background: theme.customAccent }">
            <span>+</span>
            <input type="color" :value="theme.customAccent" @input="theme.setAccent(($event.target as HTMLInputElement).value)" />
          </label>
        </div>

        <h3>背景纹理</h3>
        <div class="chip-row">
          <span v-for="b in bgs" :key="b.key" :class="['chip', { active: theme.bg === b.key }]" @click="theme.setBg(b.key)">{{ b.label }}</span>
        </div>
      </div>

      <!-- 播放设置 -->
      <div v-show="tab === 'playback'" class="tab-body">
        <div class="setting-row">
          <div>
            <div class="setting-label">自动播放下一集</div>
            <div class="setting-desc">当前视频结束后自动跳转并播放下一集</div>
          </div>
          <button :class="['toggle', { on: settings.autoPlayNext }]" @click="settings.toggleAutoPlayNext()">
            <span class="toggle-knob"></span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.overlay {
  position: fixed; inset: 0; z-index: 1000;
  background: rgba(0,0,0,.6); backdrop-filter: blur(4px);
  display: flex; align-items: center; justify-content: center;
}
.modal {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: 16px; width: 440px; max-width: 92vw; max-height: 80vh;
  overflow-y: auto; box-shadow: 0 16px 64px rgba(0,0,0,.6);
  animation: modalIn .2s ease;
}
@keyframes modalIn { from { opacity: 0; transform: scale(.95); } to { opacity: 1; transform: scale(1); } }
.modal-header { display: flex; justify-content: space-between; align-items: center; padding: 20px 24px 0; }
.modal-header h2 { font-size: 18px; }
.close-btn { background: none; border: none; color: var(--text-dim); font-size: 20px; cursor: pointer; }
.close-btn:hover { color: var(--text); }

.tabs { display: flex; gap: 4px; padding: 16px 24px 0; border-bottom: 1px solid var(--border); }
.tabs button {
  background: none; border: none; border-bottom: 2px solid transparent;
  color: var(--text-dim); padding: 10px 18px; font-size: 13px; cursor: pointer;
  transition: all .2s; margin-bottom: -1px;
}
.tabs button.active { color: var(--accent); border-bottom-color: var(--accent); }

.tab-body { padding: 24px; }
.tab-body h3 { font-size: 12px; color: var(--text-muted); margin: 16px 0 8px; text-transform: uppercase; letter-spacing: 1px; }
.tab-body h3:first-child { margin-top: 0; }

.chip-row { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  display: inline-flex; align-items: center; gap: 5px; padding: 6px 14px;
  border-radius: 14px; font-size: 12px; cursor: pointer;
  background: var(--card); color: var(--text-dim);
  border: 1px solid var(--border); transition: all .15s;
}
.chip:hover { border-color: var(--border-hover); }
.chip.active { background: var(--accent); color: #000; border-color: var(--accent); font-weight: 600; }
.dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

.palette { display: flex; gap: 8px; flex-wrap: wrap; }
.swatch {
  width: 36px; height: 36px; border-radius: 10px; border: 2px solid transparent;
  cursor: pointer; transition: all .15s; padding: 0;
}
.swatch:hover { transform: scale(1.12); }
.swatch.active { border-color: #fff; box-shadow: 0 0 0 2px var(--accent); }
.picker { display: flex; align-items: center; justify-content: center; border-style: dashed; border-color: var(--border-hover); position: relative; }
.picker span { color: #fff; font-size: 18px; font-weight: 700; text-shadow: 0 1px 3px rgba(0,0,0,.5); pointer-events: none; }
.picker input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }

/* 播放设置 */
.setting-row { display: flex; justify-content: space-between; align-items: center; padding: 12px 0; }
.setting-label { font-size: 14px; font-weight: 600; }
.setting-desc { font-size: 12px; color: var(--text-muted); margin-top: 2px; }

.toggle {
  width: 48px; height: 28px; border-radius: 14px;
  border: none; cursor: pointer; transition: all .2s;
  background: var(--border); position: relative; flex-shrink: 0;
}
.toggle.on { background: var(--accent); }
.toggle-knob {
  position: absolute; top: 3px; left: 3px;
  width: 22px; height: 22px; border-radius: 50%;
  background: #fff; transition: all .2s;
  box-shadow: 0 1px 3px rgba(0,0,0,.2);
}
.toggle.on .toggle-knob { left: 23px; }
</style>
