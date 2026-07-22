<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'

const props = withDefaults(defineProps<{ count?: number }>(), { count: 40 })

const canvas = ref<HTMLCanvasElement>()

interface Particle {
  x: number; y: number; vx: number; vy: number
  r: number; opacity: number
}

let W = 0, H = 0
let particles: Particle[] = []
let animId = 0
const MOUSE_RADIUS = 130
const CONNECT_DIST = 130
const mouse = { x: -999, y: -999 }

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
    })
  }
}

function draw() {
  if (!canvas.value) return
  const ctx = canvas.value.getContext('2d')!
  ctx.clearRect(0, 0, W, H)

  for (let i = 0; i < particles.length; i++) {
    const p = particles[i]
    p.x += p.vx; p.y += p.vy
    if (p.x < -20) p.x = W + 20
    if (p.x > W + 20) p.x = -20
    if (p.y < -20) p.y = H + 20
    if (p.y > H + 20) p.y = -20

    // 光晕
    const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 3)
    grad.addColorStop(0, `rgba(255,100,160,${p.opacity * 0.9})`)
    grad.addColorStop(0.4, `rgba(255,64,136,${p.opacity * 0.3})`)
    grad.addColorStop(1, 'rgba(255,64,136,0)')
    ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 3, 0, Math.PI * 2)
    ctx.fillStyle = grad; ctx.fill()

    // 核心
    ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
    ctx.fillStyle = `rgba(255,160,190,${p.opacity + 0.15})`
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

    // 连线
    for (let j = i + 1; j < particles.length; j++) {
      const q = particles[j]
      const ddx = p.x - q.x, ddy = p.y - q.y
      const dd = Math.sqrt(ddx * ddx + ddy * ddy)
      if (dd < CONNECT_DIST) {
        let a = (1 - dd / CONNECT_DIST)
        a = a * a * 0.1
        ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y)
        ctx.strokeStyle = `rgba(255,100,160,${a})`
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
  resize()
  initParticles()
  animId = requestAnimationFrame(draw)
  window.addEventListener('resize', resize)
  document.addEventListener('mousemove', onMouseMove)
  document.addEventListener('mouseleave', onMouseLeave)
  document.addEventListener('touchmove', onTouchMove, { passive: true })
  document.addEventListener('touchend', onTouchEnd)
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
