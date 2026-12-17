import { defineStore } from 'pinia'
import { ref } from 'vue'
import {
  WallpaperEngine,
  type WallpaperState,
} from '@platform/wallpaper_engine/wallpaper-engine.js'
import { MV_BASE } from '@/api/client'

/**
 * 壁纸引擎（公共组件 web-server\components\platform\web\wallpaper_engine）。
 *
 * 渲染、切换、持久化（服务端 /api/wallpaper + localStorage）全部由公共组件负责；
 * 本 store 只做三件事：
 *   1. 全局唯一 engine 实例（live 打开：场景壁纸走 WebWallGL 实时渲染，失败自动降级静态封面）
 *   2. 把引擎状态镜像成响应式 ref，供组件使用
 *   3. 在 App 启动时触发一次 restore()（服务端优先，网络失败回退 localStorage）
 */
export const useWallpaperStore = defineStore('wallpaper', () => {
  const url = ref('')
  const kind = ref('')
  const fit = ref('cover')
  const opacity = ref(0.25)
  const ready = ref(false)

  const engine = new WallpaperEngine({
    apiBase: MV_BASE,
    storage: 'mediavault',
    opacity: 0.25,
    live: true,
  })

  function sync(state: WallpaperState) {
    url.value = state.url || ''
    kind.value = state.kind || ''
    fit.value = state.fit || 'cover'
    opacity.value = typeof state.opacity === 'number' ? state.opacity : 0.25
  }
  engine.subscribe(sync)
  sync(engine.snapshot())

  let restorePromise: Promise<WallpaperState> | null = null

  /** 恢复上次壁纸（App 启动时调用；重复调用共享同一个 Promise） */
  function restore() {
    if (!restorePromise) {
      restorePromise = engine
        .restore()
        .then((state) => {
          sync(state)
          ready.value = true
          return state
        })
        .catch((err) => {
          ready.value = true
          throw err
        })
    }
    return restorePromise
  }

  return { engine, url, kind, fit, opacity, ready, restore }
})
