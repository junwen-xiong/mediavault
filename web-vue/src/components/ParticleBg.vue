<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import { useThemeStore } from '@/stores/theme'

const props = withDefaults(defineProps<{ count?: number }>(), { count: 40 })

const canvas = ref<HTMLCanvasElement>()
const theme = useThemeStore()

interface Particle {
  x: number; y: number; vx: number; vy: number
  r: number; opacity: number; hue: number
}

let W = 0, H = 0
let particles: Particle[] = []
let animId = 0
const MOUSE_RADIUS = 130
const CONNECT_DIST = 130
const mouse = { x: -999, y: -999 }

// 粒子颜色：优先读 store 的独立色，auto 则用强调色
function accentColor(): string {
  const custom = theme.particleColor
  if (custom && custom !== 'auto') return custom
  return getComputedStyle(document.documentElement).getPropertyValue('--accent-color').trim() || '#a855f7'
}

// hex → rgb 数组
function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
}

function rgbaStr(rgb: [number, number, number], a: number): string {
  return `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`
}

function resize() {
  if (!canvas.value) return
  W = canvas.value.width = window.innerWidth
  H = canvas.value.height = window.innerHeight
}

function initParticles() {
  particles = []
  for (let i = 0; i < props.count; i++) {
    particles.push({
      x: Math.random() * W,
      y: Math.random() * H,
      vx: (Math.random() - 0.5) * 0.5,
      vy: (Math.random() - 0.5) * 0.5,
      r: Math.random() * 1.6 + 0.5,
      opacity: Math.random() * 0.3 + 0.12,
      hue: Math.random() * 0.3 + 0.7, // 0.7~1.0 亮度变化
    })
  }
}

function draw() {
  if (!canvas.value) return
  const ctx = canvas.value.getContext('2d')!
  ctx.clearRect(0, 0, W, H)

  const base = hexToRgb(accentColor())

  for (let i = 0; i < particles.length; i++) {
    const p = particles[i]
    p.x += p.vx; p.y += p.vy
    if (p.x < -20) p.x = W + 20
    if (p.x > W + 20) p.x = -20
    if (p.y < -20) p.y = H + 20
    if (p.y > H + 20) p.y = -20

    // 光晕 — 强调色半透明
    const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 3)
    grad.addColorStop(0, rgbaStr(base, p.opacity * 0.9 * p.hue))
    grad.addColorStop(0.4, rgbaStr(base, p.opacity * 0.3 * p.hue))
    grad.addColorStop(1, rgbaStr(base, 0))
    ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 3, 0, Math.PI * 2)
    ctx.fillStyle = grad; ctx.fill()

    // 核心白点 — 强调色偏白
    const bright: [number, number, number] = [
      Math.min(255, base[0] + 80),
      Math.min(255, base[1] + 80),
      Math.min(255, base[2] + 80),
    ]
    ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
    ctx.fillStyle = rgbaStr(bright, p.opacity + 0.15)
    ctx.fill()

    // 鼠标排斥
    const dx = p.x - mouse.x, dy = p.y - mouse.y
    const dist = Math.sqrt(dx * dx + dy * dy)
    if (dist < MOUSE_RADIUS && dist > 0) {
      let f = (1 - dist / MOUSE_RADIUS)
      f = f * f * 1.4
      p.vx += (dx / dist) * f * 0.05
      p.vy += (dy / dist) * f * 0.05
    }

    // 连线 — 强调色半透明
    for (let j = i + 1; j < particles.length; j++) {
      const q = particles[j]
      const ddx = p.x - q.x, ddy = p.y - q.y
      const dd = Math.sqrt(ddx * ddx + ddy * ddy)
      if (dd < CONNECT_DIST) {
        let a = (1 - dd / CONNECT_DIST)
        a = a * a * 0.1
        ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y)
        ctx.strokeStyle = rgbaStr(base, a)
        ctx.lineWidth = 0.5; ctx.stroke()
      }
    }
    p.vx *= 0.997; p.vy *= 0.997
  }
  animId = requestAnimationFrame(draw)
}

function onMouseMove(e: MouseEvent) { mouse.x = e.clientX; mouse.y = e.clientY }
function onMouseLeave() { mouse.x = -999; mouse.y = -999 }
function onTouchMove(e: TouchEvent) {
  mouse.x = e.touches[0].clientX; mouse.y = e.touches[0].clientY
}
function onTouchEnd() { mouse.x = -999; mouse.y = -999 }

onMounted(() => {
  // 使用 body 下的 #particles canvas，不创建自己的
  canvas.value = document.getElementById('particles') as HTMLCanvasElement
  if (!canvas.value) return
  resize()
  initParticles()
  animId = requestAnimationFrame(draw)
  window.addEventListener('resize', resize)
  document.addEventListener('mousemove', onMouseMove)
  document.addEventListener('mouseleave', onMouseLeave)
  document.addEventListener('touchmove', onTouchMove, { passive: true })
  document.addEventListener('touchend', onTouchEnd)
})

watch(() => props.count, () => {
  initParticles()
})

onUnmounted(() => {
  cancelAnimationFrame(animId)
  window.removeEventListener('resize', resize)
  document.removeEventListener('mousemove', onMouseMove)
  document.removeEventListener('mouseleave', onMouseLeave)
  document.removeEventListener('touchmove', onTouchMove)
  document.removeEventListener('touchend', onTouchEnd)
})
</script>

<template>
  <canvas ref="canvas" id="particles"></canvas>
</template>
