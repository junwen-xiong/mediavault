<script setup lang="ts">
import { ref, computed, onUnmounted } from 'vue'
import { useSettingsStore, FONT_COLORS } from '@/stores/settings'
import ColorPalette from '@/components/ColorPalette.vue'

const settings = useSettingsStore()
const fontApplied = ref(false)
const fontPalette = computed(() => FONT_COLORS.map(c => c.color))

let appliedTimer: number | undefined
function applyFont() {
  fontApplied.value = true
  settings.commitFont()
  window.clearTimeout(appliedTimer)
  appliedTimer = window.setTimeout(() => { fontApplied.value = false }, 1500)
}
onUnmounted(() => window.clearTimeout(appliedTimer))
</script>

<template>
  <div class="setting-section">
    <div class="setting-group">
      <div class="sg-label">字体</div>
      <div class="chip-row">
        <span v-for="f in settings.families" :key="f.key" :class="['chip', { active: settings.fontFamily === f.key }]" @click="settings.setFont(f.key)">{{ f.label }}</span>
      </div>
    </div>
    <div class="setting-group">
      <div class="sg-label">字号</div>
      <div class="slider-row">
        <span class="slider-label">A</span>
        <input type="range" min="12" max="20" step="1" :value="settings.fontSize" @input="settings.fontSize = Number(($event.target as HTMLInputElement).value)" class="slider" />
        <span class="slider-label fs-big">A</span>
        <span class="slider-val">{{ settings.fontSize }}px</span>
      </div>
    </div>
    <div class="setting-group">
      <div class="sg-label">字体颜色</div>
      <div class="sg-desc">推荐配色</div>
      <div class="chip-row">
        <span v-for="c in FONT_COLORS" :key="c.key" :class="['chip', { active: settings.fontColor === c.key }]" :style="{ borderColor: c.key === 'auto' ? 'transparent' : c.color, color: c.color }" @click="settings.fontColor = c.key">
          <span class="dot" :style="{ background: c.color }"></span>{{ c.label }}
        </span>
      </div>
      <div class="sg-desc" style="margin-top:8px">或自选颜色</div>
      <ColorPalette v-model="settings.fontColor" :colors="fontPalette" />
    </div>

    <button class="apply-btn" :style="{ background: 'var(--accent-color, var(--accent))', color: '#000' }" @click="applyFont">{{ fontApplied ? '已应用 ✓' : '应用' }}</button>
  </div>
</template>

<style scoped>
.setting-section { padding: 0 0 20px; }
.setting-group { padding: 12px 0; border-bottom: 1px solid rgba(255,255,255,0.04); display: flex; flex-direction: column; gap: 6px; }
.sg-label { font-size: 13px; font-weight: 600; }
.chip-row { display: flex; gap: 6px; flex-wrap: wrap; }
.chip { display: inline-flex; align-items: center; gap: 5px; padding: 5px 12px; border-radius: 12px; font-size: 12px; cursor: pointer; background: var(--card); color: var(--text-dim); border: 1px solid var(--border); transition: all .15s; }
.chip:hover { border-color: var(--border-hover); }
.chip.active { background: var(--accent); color: #000; border-color: var(--accent); font-weight: 600; }
.dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
.slider-row { display: flex; align-items: center; gap: 8px; }
.slider-label { font-size: 13px; color: var(--text-dim); }
.slider-label.fs-big { font-size: 18px; }
.slider-val { font-size: 12px; color: var(--accent-color, var(--accent)); font-weight: 600; min-width: 32px; }
.slider { flex: 1; accent-color: var(--accent-color, var(--accent)); height: 4px; }
.apply-btn { margin-top: 12px; padding: 10px; border: none; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer; width: 100%; }
.apply-btn:hover { filter: brightness(1.15); }
</style>
