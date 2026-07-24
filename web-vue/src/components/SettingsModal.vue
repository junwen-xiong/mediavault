<script setup lang="ts">
import { ref } from 'vue'
import { useThemeStore, PALETTE, type BgName } from '@/stores/theme'
import { useSettingsStore, FONT_COLORS } from '@/stores/settings'

const emit = defineEmits<{ close: [] }>()
const theme = useThemeStore()
const settings = useSettingsStore()
const fontColors = FONT_COLORS
const tab = ref<'theme' | 'playback' | 'font'>('theme')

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
        <button :class="{ active: tab === 'font' }" @click="tab = 'font'">🔤 字体</button>
      </div>

      <div class="modal-body">
        <!-- ── 皮肤 ── -->
        <div v-show="tab === 'theme'">
          <h3>背景纹理</h3>
          <div class="chip-row">
            <span v-for="b in bgs" :key="b.key" :class="['chip', { active: theme.bg === b.key }]" @click="theme.setBg(b.key)">{{ b.label }}</span>
          </div>

          <h3>背景色</h3>
          <div class="palette">
            <button v-for="c in PALETTE" :key="c" :class="['swatch', { active: theme.accent === c }]" :style="{ background: c }" @click="theme.setAccent(c)"></button>
            <label class="swatch picker" :style="{ background: theme.accent }">
              <span>+</span>
              <input type="color" :value="theme.accent" @input="theme.setAccent(($event.target as HTMLInputElement).value)" />
            </label>
          </div>

          <h3>卡片颜色</h3>
          <div class="palette">
            <button v-for="c in PALETTE" :key="c" :class="['swatch', { active: theme.cardColor === c }]" :style="{ background: c }" @click="theme.cardColor = c"></button>
            <label class="swatch picker" :style="{ background: theme.cardColor }">
              <span>+</span>
              <input type="color" :value="theme.cardColor" @input="theme.cardColor = ($event.target as HTMLInputElement).value" />
            </label>
          </div>
          <div class="font-size-row" style="margin-top:8px">
            <span class="fs-label">暗</span>
            <input type="range" min="0.2" max="0.7" step="0.05" :value="theme.cardAlpha" @input="theme.cardAlpha = Number(($event.target as HTMLInputElement).value)" class="fs-slider" />
            <span class="fs-label fs-big">亮</span>
            <span class="fs-val">{{ Math.round(theme.cardAlpha * 100) }}%</span>
          </div>

          <button class="apply-btn" :style="{ background: theme.accent, color: '#000' }" @click="theme.commit()">应用</button>
        </div>

        <!-- ── 播放 ── -->
        <div v-show="tab === 'playback'">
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

        <!-- ── 字体 ── -->
        <div v-show="tab === 'font'">
          <h3>字体</h3>
          <div class="chip-row">
            <span
              v-for="f in settings.families" :key="f.key"
              :class="['chip', { active: settings.fontFamily === f.key }]"
              @click="settings.setFont(f.key)"
            >{{ f.label }}</span>
          </div>

          <h3>字号</h3>
          <div class="font-size-row">
            <span class="fs-label">A</span>
            <input
              type="range" min="12" max="20" step="1"
              :value="settings.fontSize"
              @input="settings.fontSize = Number(($event.target as HTMLInputElement).value); settings.save()"
              class="fs-slider"
            />
            <span class="fs-label fs-big">A</span>
            <span class="fs-val">{{ settings.fontSize }}px</span>
          </div>

          <h3>字体颜色</h3>
          <div class="chip-row">
            <span
              v-for="c in fontColors" :key="c.key"
              :class="['chip', { active: settings.fontColor === c.key }]"
              :style="{ borderColor: c.key === 'auto' ? 'transparent' : c.color, color: c.color }"
              @click="settings.fontColor = c.key; settings.save()"
            >
              <span class="dot" :style="{ background: c.color }"></span>{{ c.label }}
            </span>
          </div>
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
  border-radius: 16px; width: 440px; max-width: 92vw; max-height: 85vh;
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
.tabs button.active { color: var(--accent-color, var(--accent)); border-bottom-color: var(--accent-color, var(--accent)); }

.modal-body { padding: 24px; height: 390px; overflow-y: auto; }

/* 统一节标题 */
.modal-body h3 { font-size: 12px; color: var(--text-muted); margin: 16px 0 8px; text-transform: uppercase; letter-spacing: 1px; }
.modal-body h3:first-child { margin-top: 0; }

.chip-row { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  display: inline-flex; align-items: center; gap: 5px; padding: 6px 14px;
  border-radius: 14px; font-size: 12px; cursor: pointer;
  background: var(--card); color: var(--text-dim);
  border: 1px solid var(--border); transition: all .15s;
}
.chip:hover { border-color: var(--border-hover); }
.chip.active { background: var(--accent); color: #000; border-color: var(--accent-color, var(--accent)); font-weight: 600; }
.dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

.palette { display: flex; gap: 8px; flex-wrap: wrap; }
.swatch {
  width: 36px; height: 36px; border-radius: 10px; border: 2px solid transparent;
  cursor: pointer; transition: all .15s; padding: 0;
}
.swatch:hover { transform: scale(1.12); }
.swatch.active { border-color: #fff; box-shadow: 0 0 0 2px var(--accent-color, var(--accent)); }
.picker { display: flex; align-items: center; justify-content: center; border-style: dashed; border-color: var(--border-hover); position: relative; }
.picker span { color: #fff; font-size: 18px; font-weight: 700; text-shadow: 0 1px 3px rgba(0,0,0,.5); pointer-events: none; }
.picker input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }

.apply-btn {
  margin-top: 16px; width: 100%;
  border: none; padding: 12px; border-radius: 10px; font-size: 14px;
  font-weight: 700; cursor: pointer; transition: all .2s;
}
.apply-btn:hover { filter: brightness(1.2); }

/* 播放 */
.setting-row { display: flex; justify-content: space-between; align-items: center; padding: 12px 0 0; }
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

/* 字体 */
.font-size-row { display: flex; align-items: center; gap: 12px; }
.fs-label { font-size: 14px; color: var(--text-dim); }
.fs-label.fs-big { font-size: 22px; }
.fs-val { font-size: 13px; color: var(--accent-color, var(--accent)); font-weight: 600; min-width: 40px; }
.fs-slider { flex: 1; accent-color: var(--accent); cursor: pointer; height: 6px; }
</style>
