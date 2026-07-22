import { defineStore } from 'pinia'
import { ref } from 'vue'

export type ThemeName = 'dark' | 'ocean' | 'forest' | 'amber' | 'light' | 'custom'
export type BgName = 'none' | 'gradient' | 'dots' | 'grid' | 'image'

export const PALETTE = [
  '#00b894', '#2dd4bf', '#4ade80', '#a3e635',
  '#e9a040', '#fbbf24', '#f59e0b', '#d97706',
  '#60a5fa', '#38bdf8', '#3b82f6', '#6366f1',
  '#a855f7', '#c084fc', '#d946ef', '#e879f9',
  '#ff4088', '#e94560', '#f87171', '#ef4444',
  '#6ee7b7', '#34d399', '#14b8a6', '#0ea5e9',
]

const THEMES: Record<ThemeName, Record<string, string>> = {
  dark:  { bg:'#060b14', surface:'#0b1120', card:'#111827', border:'#1e2d45', borderHover:'#2d3f5a', text:'#cdd6e0', textDim:'#8899b0', textMuted:'#596880', green:'#00b894', amber:'#e9a040', red:'#e94560', blue:'#60a5fa', accent:'#00b894' },
  ocean: { bg:'#070d1a', surface:'#0c162c', card:'#111d3b', border:'#1a3058', borderHover:'#284477', text:'#c8d6f0', textDim:'#7d93c0', textMuted:'#4a6088', green:'#2dd4bf', amber:'#f59e0b', red:'#f87171', blue:'#38bdf8', accent:'#2dd4bf' },
  forest:{ bg:'#0a120e', surface:'#0f1a14', card:'#152218', border:'#1d3828', borderHover:'#2a4d38', text:'#c8e6d0', textDim:'#7daa88', textMuted:'#4a7058', green:'#4ade80', amber:'#fbbf24', red:'#f87171', blue:'#60a5fa', accent:'#4ade80' },
  amber: { bg:'#140f0a', surface:'#1c1510', card:'#261c14', border:'#3d2a18', borderHover:'#5a3d22', text:'#e8d5c0', textDim:'#b89570', textMuted:'#7a5c40', green:'#a3e635', amber:'#fbbf24', red:'#f87171', blue:'#60a5fa', accent:'#fbbf24' },
  light: { bg:'#f0f2f5', surface:'#ffffff', card:'#ffffff', border:'#dde1e6', borderHover:'#c0c7d0', text:'#1a1d23', textDim:'#5f6b7a', textMuted:'#8b95a5', green:'#0d9488', amber:'#d97706', red:'#dc2626', blue:'#2563eb', accent:'#0d9488' },
  custom:{ bg:'#060b14', surface:'#0b1120', card:'#111827', border:'#1e2d45', borderHover:'#2d3f5a', text:'#cdd6e0', textDim:'#8899b0', textMuted:'#596880', green:'#00b894', amber:'#e9a040', red:'#e94560', blue:'#60a5fa', accent:'#a855f7' },
}

export const useThemeStore = defineStore('theme', () => {
  const theme = ref<ThemeName>('dark')
  const bg = ref<BgName>('none')
  const bgImage = ref('')
  const bgFit = ref('cover')
  const bgOpacity = ref(0.25)
  const customAccent = ref('#a855f7')

  function load() {
    try {
      const d = JSON.parse(localStorage.getItem('mv-theme') || '{}')
      if (d.theme) theme.value = d.theme
      if (d.bg) bg.value = d.bg
      if (d.bgImage) bgImage.value = d.bgImage
      if (d.bgFit) bgFit.value = d.bgFit
      if (d.bgOpacity) bgOpacity.value = d.bgOpacity
      if (d.customAccent) customAccent.value = d.customAccent
    } catch { /* ignore */ }
  }

  function save() {
    localStorage.setItem('mv-theme', JSON.stringify({
      theme: theme.value, bg: bg.value,
      bgImage: bgImage.value, bgFit: bgFit.value, bgOpacity: bgOpacity.value,
      customAccent: customAccent.value,
    }))
  }

  function _applyColors(vars: Record<string, string>) {
    const root = document.documentElement
    for (const [k, v] of Object.entries(vars)) {
      root.style.setProperty(`--${k}`, v)
    }
  }

  function apply() {
    document.documentElement.setAttribute('data-theme', theme.value)
    document.documentElement.setAttribute('data-bg', bg.value)

    if (bg.value === 'image' && bgImage.value) {
      document.documentElement.style.setProperty('--custom-bg-image', `url(${bgImage.value})`)
      document.documentElement.style.setProperty('--custom-bg-fit', bgFit.value)
      document.documentElement.style.setProperty('--custom-bg-opacity', String(bgOpacity.value))
    }

    const colors = theme.value === 'custom'
      ? { ...THEMES.dark, accent: customAccent.value }
      : THEMES[theme.value]
    if (colors) _applyColors(colors)
  }

  function applyAndSave() { save(); apply() }

  function setTheme(t: ThemeName) { theme.value = t; applyAndSave() }
  function setBg(b: BgName) { bg.value = b; applyAndSave() }
  function setAccent(color: string) { customAccent.value = color; theme.value = 'custom'; applyAndSave() }

  // 初始化
  load()
  apply()

  return { theme, bg, bgImage, bgFit, bgOpacity, customAccent, setTheme, setBg, setAccent, apply, load, save }
})
