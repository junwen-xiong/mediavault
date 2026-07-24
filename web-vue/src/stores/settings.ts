import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

const DEFAULTS = {
  autoPlayNext: true,
  fontFamily: 'system',
  fontSize: 14,
  fontColor: 'auto',
}

export const FONT_COLORS = [
  { key: 'auto', label: '跟随皮肤', color: '#888' },
  { key: '#cdd6e0', label: '冷白', color: '#cdd6e0' },
  { key: '#e8d8c0', label: '暖白', color: '#e8d8c0' },
  { key: '#93c5fd', label: '天蓝', color: '#93c5fd' },
  { key: '#a78bfa', label: '淡紫', color: '#a78bfa' },
  { key: '#f0b860', label: '琥珀', color: '#f0b860' },
  { key: '#6ee7b7', label: '青绿', color: '#6ee7b7' },
  { key: 'linear-gradient(135deg, #60a5fa, #a855f7, #e9a040)', label: '日落', color: '#f59e0b' },
  { key: 'linear-gradient(135deg, #00b894, #38bdf8, #a855f7)', label: '极光', color: '#38bdf8' },
  { key: 'linear-gradient(135deg, #ff4088, #f59e0b, #fbbf24)', label: '火焰', color: '#f59e0b' },
]

export const useSettingsStore = defineStore('settings', () => {
  const autoPlayNext = ref(true)
  const fontFamily = ref('system')
  const fontSize = ref(14)
  const fontColor = ref('auto')

  const fontColors = FONT_COLORS

  const families: { key: string; label: string; css: string }[] = [
    { key: 'system', label: '系统默认', css: '-apple-system, "Microsoft YaHei", "PingFang SC", sans-serif' },
    { key: 'yahei', label: '微软雅黑', css: '"Microsoft YaHei", sans-serif' },
    { key: 'pingfang', label: '苹方', css: '"PingFang SC", "Hiragino Sans GB", sans-serif' },
    { key: 'song', label: '宋体', css: '"Noto Serif CJK SC", "SimSun", serif' },
    { key: 'mono', label: '等宽', css: '"JetBrains Mono", "Fira Code", "Consolas", monospace' },
  ]

  function load() {
    try {
      // 兼容旧 key mv-playback
      const old = JSON.parse(localStorage.getItem('mv-playback') || '{}')
      const d = JSON.parse(localStorage.getItem('mv-settings') || '{}')
      autoPlayNext.value = d.autoPlayNext ?? old.autoPlayNext ?? DEFAULTS.autoPlayNext
      fontFamily.value = d.fontFamily ?? DEFAULTS.fontFamily
      fontSize.value = d.fontSize ?? DEFAULTS.fontSize
      fontColor.value = d.fontColor ?? DEFAULTS.fontColor
    } catch { /* ignore */ }
  }

  function save() {
    localStorage.setItem('mv-settings', JSON.stringify({
      autoPlayNext: autoPlayNext.value,
      fontFamily: fontFamily.value,
      fontSize: fontSize.value,
      fontColor: fontColor.value,
    }))
    applyFont()
  }

  function applyFont() {
    const root = document.documentElement.style
    const f = families.find(x => x.key === fontFamily.value)
    root.setProperty('--mv-font', f?.css || families[0].css)
    root.setProperty('--mv-font-size', fontSize.value + 'px')
    const isGrad = fontColor.value.startsWith('linear-gradient')
    document.body.classList.toggle('has-font-gradient', isGrad)
    if (fontColor.value === 'auto') {
      root.removeProperty('--mv-font-color')
    } else if (isGrad) {
      root.setProperty('--mv-font-gradient', fontColor.value)
      root.removeProperty('--mv-font-color')
    } else {
      root.setProperty('--mv-font-color', fontColor.value)
    }
  }

  function toggleAutoPlayNext() { autoPlayNext.value = !autoPlayNext.value; save() }
  function setFont(key: string) { fontFamily.value = key }
  function commitFont() { save(); applyFont() }

  load()
  applyFont()

  return { autoPlayNext, fontFamily, fontSize, fontColor, families, fontColors, toggleAutoPlayNext, setFont, commitFont, load, save, applyFont }
})
