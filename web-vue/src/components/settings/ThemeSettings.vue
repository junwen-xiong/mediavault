<script setup lang="ts">
import { useThemeStore, type BgName } from '@/stores/theme'
import ColorPalette from '@/components/ColorPalette.vue'

const theme = useThemeStore()

const bgs: { key: BgName; label: string }[] = [
  { key: 'none', label: '纯色' },
  { key: 'gradient', label: '渐变' },
  { key: 'dots', label: '网点' },
  { key: 'grid', label: '网格' },
]
</script>

<template>
  <div class="setting-section">
    <div class="setting-group">
      <div class="sg-label">背景色</div>
      <div class="sg-desc">页面底色和 UI 高亮</div>
      <ColorPalette v-model="theme.accent" />
    </div>

    <div class="setting-group">
      <div class="sg-label">卡片颜色</div>
      <div class="sg-desc">独立于背景色</div>
      <ColorPalette v-model="theme.cardColor" />
      <div class="slider-row">
        <span class="slider-label">暗</span>
        <input type="range" min="0.2" max="0.7" step="0.05" :value="theme.cardAlpha" @input="theme.cardAlpha = Number(($event.target as HTMLInputElement).value)" class="slider" />
        <span class="slider-label">亮</span>
        <span class="slider-val">{{ Math.round(theme.cardAlpha * 100) }}%</span>
      </div>
    </div>

    <div class="setting-group">
      <div class="sg-label">背景纹理</div>
      <div class="chip-row">
        <span v-for="b in bgs" :key="b.key" :class="['chip', { active: theme.bg === b.key }]" @click="theme.setBg(b.key)">{{ b.label }}</span>
      </div>
    </div>

    <button class="apply-btn" :style="{ background: theme.accent, color: '#000' }" @click="theme.commit()">应用</button>
  </div>
</template>

<style scoped>
.setting-section { padding: 0 0 20px; }
.setting-group { padding: 12px 0; border-bottom: 1px solid rgba(255,255,255,0.04); display: flex; flex-direction: column; gap: 6px; }
.sg-label { font-size: 13px; font-weight: 600; }
.sg-desc { font-size: 11px; color: var(--text-muted); }
.slider-row { display: flex; align-items: center; gap: 8px; }
.slider-label { font-size: 13px; color: var(--text-dim); }
.slider-val { font-size: 12px; color: var(--accent-color, var(--accent)); font-weight: 600; min-width: 32px; }
.slider { flex: 1; accent-color: var(--accent-color, var(--accent)); height: 4px; }
.chip-row { display: flex; gap: 6px; flex-wrap: wrap; }
.chip { display: inline-flex; align-items: center; gap: 5px; padding: 5px 12px; border-radius: 12px; font-size: 12px; cursor: pointer; background: var(--card); color: var(--text-dim); border: 1px solid var(--border); transition: all .15s; }
.chip:hover { border-color: var(--border-hover); }
.chip.active { background: var(--accent); color: #000; border-color: var(--accent); font-weight: 600; }
.apply-btn { margin-top: 12px; padding: 10px; border: none; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer; width: 100%; }
.apply-btn:hover { filter: brightness(1.15); }
</style>
