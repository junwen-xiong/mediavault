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

/** 两色混合 → hex，ratio 为 color2 占比 */
function mixColor(c1: string, c2: string, ratio: number): string {
  const p = (h: string) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)]
  const [r1, g1, b1] = p(c1)
  const [r2, g2, b2] = p(c2)
  const r = Math.round(r1 * (1 - ratio) + r2 * ratio)
  const g = Math.round(g1 * (1 - ratio) + g2 * ratio)
  const b = Math.round(b1 * (1 - ratio) + b2 * ratio)
  return `#${r.toString(16).padStart(2, '0')}${g.toString(16).padStart(2, '0')}${b.toString(16).padStart(2, '0')}`
}

export const useThemeStore = defineStore('theme', () => {
  const accent = ref('#00b894')
  const cardColor = ref('#253050')  // 卡片色，默认偏蓝让卡片更亮
  const cardAlpha = ref(0.55)       // 卡片亮度 0.2~0.7
  const particleCount = ref(40)      // 粒子数量 0~300
  const particleColor = ref('auto')   // 粒子颜色，auto=跟强调色
  const bg = ref<BgName>('none')
  const bgImage = ref('')
  const bgFit = ref('cover')
  const bgOpacity = ref(0.25)

  function load() {
    try {
      const d = JSON.parse(localStorage.getItem('mv-theme') || '{}')
      if (d.accent) accent.value = d.accent
      if (d.cardColor) cardColor.value = d.cardColor
      if (d.cardAlpha) cardAlpha.value = d.cardAlpha
      if (d.particleCount) particleCount.value = d.particleCount
      if (d.particleColor) particleColor.value = d.particleColor
      if (d.bg) bg.value = d.bg
      if (d.bgImage) bgImage.value = d.bgImage
      if (d.bgFit) bgFit.value = d.bgFit
      if (d.bgOpacity) bgOpacity.value = d.bgOpacity
    } catch { /* ignore */ }
  }

  function save() {
    localStorage.setItem('mv-theme', JSON.stringify({
      accent: accent.value, cardColor: cardColor.value, cardAlpha: cardAlpha.value,
      particleCount: particleCount.value, particleColor: particleColor.value, bg: bg.value,
      bgImage: bgImage.value, bgFit: bgFit.value, bgOpacity: bgOpacity.value,
    }))
  }

  function apply() {
    const root = document.documentElement
    // 暗色底参数
    for (const [k, v] of Object.entries(DARK)) {
      root.style.setProperty(`--${k}`, v)
    }

    // CSS 变量
    root.style.setProperty('--accent', accent.value)
    root.style.setProperty('--accent-color', accent.value)
    // 黑底叠强调色：bg 15% / surface 22% / card 32%
    root.style.setProperty('--bg', mixColor('#000000', accent.value, 0.15))
    root.style.setProperty('--surface', mixColor('#000000', accent.value, 0.22))
    root.style.setProperty('--card', mixColor('#000000', cardColor.value, cardAlpha.value))

    root.setAttribute('data-theme', 'dark')
    // Element Plus 的暗色变量挂在 html.dark 上
    root.classList.add('dark')
    root.setAttribute('data-bg', bg.value)

    if (bg.value === 'image' && bgImage.value) {
      const url = bgImage.value
      const isVideo = url.endsWith('.mp4')
      const isWeb = url.startsWith('/api/we/web/')
      const oldVideo = document.getElementById('mv-bg-video')
      if (isWeb) {
        // 网页壁纸：iframe 铺满全屏，pointer-events:none 保证页面仍可操作
        if (oldVideo) oldVideo.remove()
        let f = document.getElementById('mv-bg-web') as HTMLIFrameElement | null
        if (!f) {
          f = document.createElement('iframe')
          f.id = 'mv-bg-web'
          f.tabIndex = -1
          f.setAttribute('aria-hidden', 'true')
          f.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;border:0;background:#000;z-index:-1;pointer-events:none;opacity:' + bgOpacity.value
          document.body.prepend(f)
        }
        f.style.opacity = String(bgOpacity.value)
        if (f.getAttribute('src') !== url) f.src = url
        root.style.removeProperty('--custom-bg-image')
      } else if (isVideo) {
        // 视频壁纸：注入 <video> 元素
        const oldFrame = document.getElementById('mv-bg-web')
        if (oldFrame) oldFrame.remove()
        let v = oldVideo as HTMLVideoElement | null
        if (!v) {
          v = document.createElement('video')
          v.id = 'mv-bg-video'
          v.autoplay = true; v.loop = true; v.muted = true; v.playsInline = true
          v.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;object-fit:cover;z-index:-1;pointer-events:none;opacity:' + bgOpacity.value
          document.body.prepend(v)
        }
        v.style.opacity = String(bgOpacity.value)
        if (v.src !== url) v.src = url
        root.style.removeProperty('--custom-bg-image')
      } else {
        // 图片壁纸（含工坊 gif 封面）
        const oldFrame = document.getElementById('mv-bg-web')
        if (oldFrame) oldFrame.remove()
        if (oldVideo) oldVideo.remove()
        root.style.setProperty('--custom-bg-image', `url(${url})`)
        root.style.setProperty('--custom-bg-fit', bgFit.value)
        root.style.setProperty('--custom-bg-opacity', String(bgOpacity.value))
      }
    } else {
      for (const id of ['mv-bg-video', 'mv-bg-web']) {
        const el = document.getElementById(id)
        if (el) el.remove()
      }
    }
  }

  function setAccent(c: string) { accent.value = c }
  function setBg(b: BgName) { bg.value = b }

  function commit() {
    save()
    try { apply() } catch { /* ignore */ }
    // 壁纸持久化到服务端库目录
    if (bg.value === 'image' && bgImage.value) {
      import('@/api/auth').then(m => m.saveWallpaper(bgImage.value, bgFit.value, bgOpacity.value)).catch(() => {})
    }
    return accent.value
  }

  // 初始化
  load()
  apply()
  // 从服务端库目录加载壁纸设置
  import('@/api/auth').then(m => m.loadWallpaper()).then(wp => {
    if (wp.url) {
      bg.value = 'image'; bgImage.value = wp.url
      bgFit.value = wp.fit; bgOpacity.value = wp.opacity
      apply()
    }
  }).catch(() => {})

  return { accent, cardColor, cardAlpha, particleCount, particleColor, bg, bgImage, bgFit, bgOpacity, setAccent, setBg, commit, apply, load, save }
})
