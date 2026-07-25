<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import Hls from 'hls.js'

const props = defineProps<{
  src: string
  poster?: string
  autoplay?: boolean
  /** 360° 全景（默认 180° 半球） */
  is360?: boolean
  /** 左右 3D — 非 VR 模式下仅显示左半帧 */
  isSBS?: boolean
  /** 上下 3D — 非 VR 模式下仅显示上半帧 */
  isOU?: boolean
}>()

const emit = defineEmits<{ ended: [] }>()

// ── DOM refs ──
const containerRef = ref<HTMLDivElement>()
const videoRef = ref<HTMLVideoElement>()
const playing = ref(false)
const showDragHint = ref(true)

// ── 内部状态 ──
let hls: Hls | null = null
let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let sphere: THREE.Mesh | null = null
let videoTexture: THREE.VideoTexture | null = null
let controls: OrbitControls | null = null
let animId = 0

// ═══════════════════════════════════════════════════
// HLS — 与 VideoPlayer 完全一致的初始化逻辑
// ═══════════════════════════════════════════════════
function setupHls(video: HTMLVideoElement, src: string, autoPlay: boolean) {
  if (hls) { hls.destroy(); hls = null }

  if (Hls.isSupported()) {
    hls = new Hls()
    if (autoPlay) {
      hls.on(Hls.Events.MANIFEST_LOADED, () => {
        video.play().catch(() => {})
      })
    }
    hls.loadSource(src)
    hls.attachMedia(video)
    hls.on(Hls.Events.ERROR, (_event, _data) => {
      if (_data.fatal) {
        if (hls) { hls.destroy(); hls = null }
        video.src = src
      }
    })
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = src
    if (autoPlay) video.play().catch(() => {})
  } else {
    video.src = src
    if (autoPlay) video.play().catch(() => {})
  }
}

// ═══════════════════════════════════════════════════
// Three.js 场景
// ═══════════════════════════════════════════════════
function initScene() {
  const video = videoRef.value!
  const container = containerRef.value!
  const w = container.clientWidth
  const h = container.clientHeight

  // ── Renderer ──
  renderer = new THREE.WebGLRenderer({ antialias: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  renderer.setSize(w, h)
  container.appendChild(renderer.domElement)

  // WebXR — 仅在 PICO/Quest 等一体机浏览器上启用，桌面不弹 VR 提示
  const isXRDevice = /PICO|Quest|OculusBrowser|VR/.test(navigator.userAgent)
  if (isXRDevice) {
    navigator.xr?.isSessionSupported?.('immersive-vr').then((ok) => {
      if (ok && renderer) renderer.xr.enabled = true
    }).catch(() => {})
  }

  // ── Scene + Camera ──
  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(75, w / Math.max(h, 1), 0.1, 100)
  camera.position.set(0, 0, 0)

  // ── 视频纹理 ──
  videoTexture = new THREE.VideoTexture(video)
  videoTexture.minFilter = THREE.LinearFilter
  videoTexture.magFilter = THREE.LinearFilter
  videoTexture.colorSpace = THREE.SRGBColorSpace

  // SBS：只取左半帧；OU：只取上半帧
  if (props.isSBS) {
    videoTexture.repeat.set(0.5, 1)
    videoTexture.offset.set(0, 0)
  } else if (props.isOU) {
    videoTexture.repeat.set(1, 0.5)
    videoTexture.offset.set(0, 0)
  }

  // ── 球体（内表面渲染） ──
  const geometry = new THREE.SphereGeometry(10, 64, 32)
  const material = new THREE.MeshBasicMaterial({
    map: videoTexture,
    side: THREE.BackSide,
  })
  sphere = new THREE.Mesh(geometry, material)
  // 旋转让纹理中缝藏在背后（相机看 -Z）
  sphere.rotation.y = Math.PI / 2
  scene.add(sphere)

  // ── 轨道控制（鼠标拖拽 / 触摸滑动） ──
  controls = new OrbitControls(camera, renderer.domElement)
  controls.enableZoom = true
  controls.zoomSpeed = 0.5
  controls.enablePan = false
  controls.rotateSpeed = 0.3
  controls.target.set(0, 0, -1)
  controls.minDistance = 0.1
  controls.maxDistance = 10
  controls.addEventListener('start', () => { showDragHint.value = false })

  // ── 渲染循环 ──
  function animate() {
    animId = requestAnimationFrame(animate)
    if (videoTexture) videoTexture.needsUpdate = true
    controls?.update()
    renderer!.render(scene!, camera!)
  }
  animate()
}

// ═══════════════════════════════════════════════════
// 公开方法
// ═══════════════════════════════════════════════════
function enterFullscreen() {
  containerRef.value?.requestFullscreen().catch(() => {})
}

function resetView() {
  if (!camera || !controls) return
  camera.rotation.set(0, 0, 0)
  controls.target.set(0, 0, -1)
  controls.update()
}

function play() {
  videoRef.value?.play().catch(() => {})
}

// ═══════════════════════════════════════════════════
// 自适应
// ═══════════════════════════════════════════════════
function onResize() {
  if (!containerRef.value || !renderer || !camera) return
  const w = containerRef.value.clientWidth
  const h = containerRef.value.clientHeight
  renderer.setSize(w, h)
  camera.aspect = w / Math.max(h, 1)
  camera.updateProjectionMatrix()
}

// ═══════════════════════════════════════════════════
// 生命周期
// ═══════════════════════════════════════════════════
onMounted(() => {
  const video = videoRef.value!
  setupHls(video, props.src, !!props.autoplay)
  initScene()
  window.addEventListener('resize', onResize)

  video.addEventListener('play', () => { playing.value = true })
  video.addEventListener('pause', () => { playing.value = false })
  video.addEventListener('ended', () => emit('ended'))
})

watch(() => props.src, (newSrc) => {
  if (newSrc && videoRef.value) {
    setupHls(videoRef.value, newSrc, !!props.autoplay)
  }
})

onUnmounted(() => {
  if (animId) cancelAnimationFrame(animId)
  if (hls) { hls.destroy(); hls = null }
  controls?.dispose()
  renderer?.dispose()
  videoTexture?.dispose()
  window.removeEventListener('resize', onResize)
})

defineExpose({ enterFullscreen })
</script>

<template>
  <div ref="containerRef" class="vr-wrap">
    <!-- 隐藏的视频源 — hls.js 注入到这里，Three.js 从这里读纹理 -->
    <video
      ref="videoRef"
      :poster="poster"
      crossorigin="anonymous"
      playsinline
      preload="auto"
      style="display:none"
    />

    <!-- 自定义 UI -->
    <div class="vr-ui">
      <button
        v-if="!playing"
        class="vr-play-btn"
        @click="play"
        title="播放"
      >
        <svg width="48" height="48" viewBox="0 0 24 24">
          <polygon points="7,4 20,12 7,20" fill="currentColor" />
        </svg>
      </button>
      <div v-if="showDragHint" class="vr-drag-hint">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M7 17l5 5 5-5"/><path d="M12 22V2"/>
        </svg>
        拖拽鼠标查看四周
      </div>
      <button class="vr-reset-btn" @click="resetView" title="重置视角">
        ⟲
      </button>
    </div>
  </div>
</template>

<style scoped>
.vr-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 9;
  max-height: 70vh;
  background: #000;
  border-radius: var(--radius);
  overflow: hidden;
  cursor: grab;
}
.vr-wrap:active {
  cursor: grabbing;
}

/* Three.js canvas 填满容器 */
.vr-wrap :deep(canvas) {
  display: block;
  width: 100% !important;
  height: 100% !important;
}

/* ── 自定义控件 ── */
.vr-ui {
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 5;
}
.vr-ui button {
  pointer-events: auto;
}

.vr-play-btn {
  position: absolute;
  inset: 0;
  margin: auto;
  width: 72px;
  height: 72px;
  border-radius: 50%;
  border: none;
  background: rgba(0, 0, 0, 0.5);
  backdrop-filter: blur(8px);
  color: #fff;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.25s;
}
.vr-play-btn:hover {
  background: rgba(192, 132, 252, 0.7);
  transform: scale(1.1);
}

.vr-drag-hint {
  position: absolute;
  top: 16px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: 20px;
  background: rgba(0, 0, 0, 0.55);
  backdrop-filter: blur(8px);
  color: rgba(255, 255, 255, 0.8);
  font-size: 13px;
  white-space: nowrap;
  pointer-events: none;
  animation: vrHintPulse 2.5s ease-in-out infinite;
}
@keyframes vrHintPulse {
  0%, 100% { opacity: 0.5; }
  50% { opacity: 1; }
}

.vr-reset-btn {
  position: absolute;
  bottom: 16px;
  right: 16px;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, 0.15);
  background: rgba(0, 0, 0, 0.5);
  backdrop-filter: blur(8px);
  color: #fff;
  font-size: 18px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
}
.vr-reset-btn:hover {
  background: rgba(255, 255, 255, 0.15);
  border-color: rgba(255, 255, 255, 0.3);
}

/* ── 响应式 ── */
@media (max-width: 1024px) {
  .vr-wrap {
    border-radius: 0;
    max-height: 50vh;
  }
}
</style>
