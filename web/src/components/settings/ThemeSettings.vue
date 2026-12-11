<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useThemeStore, PALETTE, type BgName } from '@/stores/theme'
import ColorPalette from '@/components/ColorPalette.vue'
import { listWallpapers, itemUrl, isCurrent, KIND_LABEL, type WeItem } from '@/api/we'

const theme = useThemeStore()
const applied = ref(false)

let appliedTimer: number | undefined
function applyTheme() {
  applied.value = true
  theme.commit()
  window.clearTimeout(appliedTimer)
  appliedTimer = window.setTimeout(() => { applied.value = false }, 1500)
}
onUnmounted(() => window.clearTimeout(appliedTimer))

const items = ref<WeItem[]>([])
const scanning = ref(false)
const weError = ref('')

async function loadWallpapers(refresh = false) {
  scanning.value = true
  weError.value = ''
  try {
    const res = await listWallpapers(refresh)
    items.value = res.items || []
    if (!res.available) {
      weError.value = res.error || '未找到 Wallpaper Engine（需安装并订阅创意工坊壁纸）'
    }
  } catch (e: any) {
    items.value = []
    weError.value = e?.response?.data?.error || '读取壁纸库失败'
  } finally {
    scanning.value = false
  }
}

function pick(it: WeItem) {
  theme.bg = 'image'
  theme.bgImage = itemUrl(it)
  theme.commit()
}

onMounted(() => loadWallpapers())

const fits = [
  { key: 'cover', label: '填充' },
  { key: 'contain', label: '适应' },
  { key: 'auto', label: '原始' },
]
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
        <div class="sg-desc">打开图片 → 右键「复制图片地址」→ 以 .jpg/.png/.mp4 结尾的直链才有效</div>
        <input v-model="theme.bgImage" type="text" placeholder="https://..." class="url-input" />
        <div class="chip-row" style="margin-top:4px">
          <span v-for="f in fits" :key="f.key" :class="['chip', { active: theme.bgFit === f.key }]" @click="theme.bgFit = f.key">{{ f.label }}</span>
        </div>
        <div class="slider-row" style="margin-top:4px">
          <span class="slider-label">透明度</span>
          <input type="range" min="0.05" max="0.6" step="0.05" :value="theme.bgOpacity" @input="theme.bgOpacity = Number(($event.target as HTMLInputElement).value)" class="slider" />
          <span class="slider-val">{{ Math.round(theme.bgOpacity * 100) }}%</span>
        </div>
      </template>
    </div>

    <div class="setting-group">
      <div class="sg-label">
        创意工坊壁纸
        <span class="wp-refresh" @click="loadWallpapers(true)">刷新</span>
      </div>
      <div class="sg-desc">读取本机 Wallpaper Engine 库；场景类用封面图代替实时渲染</div>
      <div v-if="scanning" class="wp-empty">扫描中…</div>
      <div v-else-if="weError" class="wp-empty">{{ weError }}</div>
      <div v-else-if="!items.length" class="wp-empty">壁纸库为空</div>
      <div v-else class="wp-grid">
        <div v-for="it in items" :key="it.id"
             :class="['wp-item', { active: isCurrent(theme.bgImage, it) }]"
             :title="it.title" @click="pick(it)">
          <img v-if="it.preview" :src="`/api/we/preview/${it.id}`" loading="lazy" alt="" />
          <div v-else class="wp-ph">{{ KIND_LABEL[it.kind] }}</div>
          <span class="wp-badge">{{ it.active ? '使用中' : KIND_LABEL[it.kind] }}</span>
          <span class="wp-name">{{ it.title }}</span>
        </div>
      </div>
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
.url-input {
  width: 100%; background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
  color: var(--text); padding: 6px 10px; border-radius: 6px; font-size: 12px; outline: none;
}
.url-input:focus { border-color: var(--accent-color, var(--accent)); }
.wp-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; max-height: 260px; overflow-y: auto; }
.wp-item {
  cursor: pointer; border-radius: 6px; overflow: hidden;
  border: 2px solid transparent; transition: all .15s;
  background: #0a0f1a;
}
.wp-item:hover { border-color: rgba(255,255,255,0.2); }
.wp-item.active { border-color: var(--accent-color, var(--accent)); box-shadow: 0 0 8px rgba(168,85,247,0.3); }
.wp-item { position: relative; }
.wp-item img { width: 100%; height: 56px; object-fit: cover; display: block; }
.wp-badge { position: absolute; top: 4px; right: 4px; background: rgba(0,0,0,.7); color: #fff; font-size: 10px; padding: 1px 5px; border-radius: 3px; }
.wp-name { font-size: 9px; color: var(--text-dim); padding: 3px 4px; display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.wp-refresh { float: right; font-size: 11px; font-weight: 400; color: var(--text-dim); cursor: pointer; }
.wp-refresh:hover { color: var(--accent-color, var(--accent)); }
.wp-empty { font-size: 11px; color: var(--text-muted); padding: 4px 0; }
.wp-ph { height: 56px; display: flex; align-items: center; justify-content: center; font-size: 10px; color: var(--text-muted); }
</style>
