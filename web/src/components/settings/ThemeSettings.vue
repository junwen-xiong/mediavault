<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useThemeStore, PALETTE, type BgName } from '@/stores/theme'
import { useWallpaperStore } from '@/stores/wallpaper'
import { MV_BASE } from '@/api/client'
import { mountWallpaperPicker, type PickerHandle } from '@platform/wallpaper_engine/wallpaper-picker.js'
import ColorPalette from '@/components/ColorPalette.vue'

const theme = useThemeStore()
const wallpaper = useWallpaperStore()
const applied = ref(false)

let appliedTimer: number | undefined
function applyTheme() {
  applied.value = true
  theme.commit()
  window.clearTimeout(appliedTimer)
  appliedTimer = window.setTimeout(() => { applied.value = false }, 1500)
}
onUnmounted(() => window.clearTimeout(appliedTimer))

// ── 壁纸选择器（公共组件 @platform/wallpaper_engine）──
// 只在背景纹理 = 壁纸时挂载；选择/透明度/适配/清除全部交给公共组件，它会立即生效并持久化。
const pickerEl = ref<HTMLElement | null>(null)
let picker: PickerHandle | null = null

function destroyPicker() {
  if (picker) {
    picker.destroy()
    picker = null
  }
}

async function mountPicker() {
  await nextTick()
  if (picker || !pickerEl.value) return
  picker = mountWallpaperPicker(pickerEl.value, {
    engine: wallpaper.engine,
    apiBase: MV_BASE,
  })
}

// 引擎状态 → 皮肤模式联动：
//   · 选了壁纸 / 选择器自动套用电脑当前壁纸 → 切到「壁纸」模式并落盘
//   · 点「清除背景」→ 回到无纹理模式
let lastUrl = wallpaper.url
const offEngine = wallpaper.engine.subscribe((state) => {
  const next = state.url || ''
  if (next && !lastUrl) {
    // 选择器首次自动套用「电脑当前壁纸」时不落盘（persist:false），这里补一次持久化
    wallpaper.engine.persistNow().catch(() => {})
  }
  lastUrl = next
  if (next) {
    if (theme.bg !== 'image') theme.setBg('image')
    theme.commit()
  } else if (theme.bg === 'image') {
    theme.setBg('none')
    theme.commit()
  }
})
onUnmounted(() => {
  offEngine()
  destroyPicker()
})

watch(() => theme.bg, (bg) => {
  if (bg === 'image') mountPicker()
  else destroyPicker()
})
onMounted(() => {
  if (theme.bg === 'image') mountPicker()
})

const bgs: { key: BgName; label: string }[] = [
  { key: 'none', label: '纯色' },
  { key: 'gradient', label: '渐变' },
  { key: 'dots', label: '网点' },
  { key: 'grid', label: '网格' },
  { key: 'image', label: '壁纸' },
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
      <template v-if="theme.bg === 'image'">
        <div class="sg-desc">读取本机 Wallpaper Engine 壁纸库；场景壁纸用 WebWallGL 实时渲染，不可用时自动回退高清静态封面</div>
        <div ref="pickerEl" class="wallpaper-picker"></div>
      </template>
    </div>

    <div class="setting-group">
      <div class="sg-label">粒子颜色</div>
      <div class="sg-desc">独立于背景色</div>
      <ColorPalette v-model="theme.particleColor" :colors="['auto', ...PALETTE]" />
    </div>

    <div class="setting-group">
      <div class="sg-label">粒子数量</div>
      <div class="sg-desc">背景粒子密度（0 = 关闭）</div>
      <div class="slider-row">
        <span class="slider-label">0</span>
        <input type="range" min="0" max="300" step="20" :value="theme.particleCount" @input="theme.particleCount = Number(($event.target as HTMLInputElement).value)" @change="theme.commit()" class="slider" />
        <span class="slider-label">300</span>
        <span class="slider-val">{{ theme.particleCount }}</span>
      </div>
    </div>

    <button class="apply-btn" :style="{ background: theme.accent, color: '#000' }" @click="applyTheme">{{ applied ? '已应用 ✓' : '应用' }}</button>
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

/* 公共壁纸选择器在 400px 设置面板里的紧凑化 */
.wallpaper-picker :deep(.wp-picker) { gap: 8px; }
.wallpaper-picker :deep(.wp-picker__title) { font-size: 13px; }
.wallpaper-picker :deep(.wp-picker__meta) { font-size: 11px; }
.wallpaper-picker :deep(.wp-picker__head) { gap: 6px; }
.wallpaper-picker :deep(.wp-btn) { font-size: 11px; padding: 4px 8px; border-radius: 6px; }
.wallpaper-picker :deep(.wp-picker__actions),
.wallpaper-picker :deep(.wp-picker__bar) { gap: 5px; }
.wallpaper-picker :deep(.wp-picker__grid) {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  min-height: 60px;
  max-height: 320px;
  overflow-y: auto;
  padding-right: 4px;
}
.wallpaper-picker :deep(.wp-card) { border-radius: 7px; }
.wallpaper-picker :deep(.wp-card__media) { aspect-ratio: 16 / 10; }
.wallpaper-picker :deep(.wp-card__badge) { top: 4px; right: 4px; font-size: 9px; padding: 1px 5px; }
.wallpaper-picker :deep(.wp-card__name) { font-size: 10px; padding: 4px 5px; }
.wallpaper-picker :deep(.wp-empty) { padding: 16px 8px; font-size: 11px; border-radius: 8px; }
.wallpaper-picker :deep(.wp-field) { font-size: 11px; gap: 5px; }
.wallpaper-picker :deep(.wp-range) { width: 80px; }
.wallpaper-picker :deep(.wp-seg .wp-btn) { padding: 4px 7px; }
.wallpaper-picker :deep(.wp-hint) { font-size: 11px; padding: 6px 8px; }
</style>
