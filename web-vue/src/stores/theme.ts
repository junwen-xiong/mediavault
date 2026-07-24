import { defineStore } from 'pinia'
import { ref } from 'vue'

export type BgName = 'none' | 'gradient' | 'dots' | 'grid' | 'image'

const DARK = {
  bg: '#060b14', surface: '#0b1120', card: '#111827',
  border: '#1e2d45', borderHover: '#2d3f5a',
  text: '#cdd6e0', textDim: '#8899b0', textMuted: '#596880',
  green: '#34d399', amber: '#e9a040', red: '#e94560', blue: '#60a5fa',
}

export const PALETTE = [
  '#00b894', '#2dd4bf', '#4ade80', '#a3e635',
  '#e9a040', '#fbbf24', '#f59e0b', '#d97706',
  '#60a5fa', '#38bdf8', '#3b82f6', '#6366f1',
  '#a855f7', '#c084fc', '#d946ef', '#e879f9',
  '#ff4088', '#e94560', '#f87171', '#ef4444',
]

export const GRADIENTS = [
  { label: '虹彩', css: 'linear-gradient(135deg, #fff 0%, #e0c0ff 10%, #b0c8ff 22%, #a0ffe0 34%, #fff0b0 46%, #ffb0cc 58%, #d0b8ff 70%, #a8d8ff 82%, #fff 100%)', solid: '#c0a8e0' },
  { label: '日落', css: 'linear-gradient(135deg, #ff4088 0%, #f59e0b 50%, #e9a040 100%)', solid: '#f59e0b' },
  { label: '极光', css: 'linear-gradient(135deg, #00b894 0%, #38bdf8 50%, #a855f7 100%)', solid: '#38bdf8' },
  { label: '火焰', css: 'linear-gradient(135deg, #ef4444 0%, #f59e0b 50%, #fbbf24 100%)', solid: '#f59e0b' },
  { label: '海洋', css: 'linear-gradient(135deg, #6366f1 0%, #3b82f6 50%, #0ea5e9 100%)', solid: '#3b82f6' },
  { label: '紫霞', css: 'linear-gradient(135deg, #a855f7 0%, #d946ef 50%, #e879f9 100%)', solid: '#c084fc' },
]

export const useThemeStore = defineStore('theme', () => {
  const accent = ref('#00b894')
  const bg = ref<BgName>('none')
  const bgImage = ref('')
  const bgFit = ref('cover')
  const bgOpacity = ref(0.25)

  function load() {
    try {
      const d = JSON.parse(localStorage.getItem('mv-theme') || '{}')
      if (d.accent) accent.value = d.accent
      if (d.bg) bg.value = d.bg
      if (d.bgImage) bgImage.value = d.bgImage
      if (d.bgFit) bgFit.value = d.bgFit
      if (d.bgOpacity) bgOpacity.value = d.bgOpacity
    } catch { /* ignore */ }
  }

  function save() {
    localStorage.setItem('mv-theme', JSON.stringify({
      accent: accent.value, bg: bg.value,
      bgImage: bgImage.value, bgFit: bgFit.value, bgOpacity: bgOpacity.value,
    }))
  }

  function apply() {
    const root = document.documentElement
    // 暗色底参数
    for (const [k, v] of Object.entries(DARK)) {
      root.style.setProperty(`--${k}`, v)
    }
    // 默认强调色兜底
    root.style.setProperty('--accent-color', accent.value.startsWith('linear-gradient') ? '#a855f7' : accent.value)
    // 强调色由用户选
    root.style.setProperty('--accent', accent.value)
    if (accent.value.startsWith('linear-gradient')) {
      // 渐变的纯色替身 — 给文字/边框/阴影用
      const g = GRADIENTS.find(x => x.css === accent.value)
      root.style.setProperty('--accent-color', g?.solid || '#a855f7')
      root.style.setProperty('--bg', DARK.bg)
    } else {
      root.style.setProperty('--accent-color', accent.value)
      root.style.setProperty('--bg', `color-mix(in srgb, ${DARK.bg} 92%, ${accent.value} 8%)`)
    }

    root.setAttribute('data-theme', 'dark')
    root.setAttribute('data-bg', bg.value)

    if (bg.value === 'image' && bgImage.value) {
      root.style.setProperty('--custom-bg-image', `url(${bgImage.value})`)
      root.style.setProperty('--custom-bg-fit', bgFit.value)
      root.style.setProperty('--custom-bg-opacity', String(bgOpacity.value))
    }
  }

  function setAccent(c: string) { accent.value = c }
  function setBg(b: BgName) { bg.value = b }

  function commit() { save(); apply(); return accent.value }

  // 初始化
  load()
  apply()

  return { accent, bg, bgImage, bgFit, bgOpacity, setAccent, setBg, commit, apply, load, save }
})
