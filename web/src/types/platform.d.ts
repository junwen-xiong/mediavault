// 共享库模块声明：壁纸在 web-server/components/platform/web/wallpaper_engine，
// 玻璃皮肤在 web-server/components/platform/web/glass（alias @platform）

declare module '@platform/wallpaper_engine/wallpaper-engine.js' {
  export interface WallpaperItem {
    id?: string
    title?: string
    kind?: 'scene' | 'video' | 'web' | 'picture' | string
    preview?: boolean
    preview_ext?: string
    preview_url?: string
    active?: boolean
    url?: string
    fallback?: boolean
  }
  export interface WallpaperState {
    url: string
    kind: string
    fit: 'cover' | 'contain' | 'auto' | string
    opacity: number
  }
  export interface WallpaperStorage {
    load(): Promise<WallpaperState | null> | WallpaperState | null
    save(state: WallpaperState): Promise<unknown> | unknown
  }
  export interface WallpaperEngineOptions {
    apiBase?: string
    storage?: 'local' | 'mediavault' | WallpaperStorage
    storageKey?: string
    opacity?: number
    fit?: string
    /** 场景壁纸用 WebWallGL 实时渲染（需要宿主提供 /api/we/live/ 与 /api/we/scene/{id}/） */
    live?: boolean
    liveUrl?: string
    liveScripts?: boolean
    liveFps?: number
    liveTimeoutMs?: number
  }
  export const KIND_LABEL: Record<string, string>
  export const FIT_LABEL: Record<string, string>
  export const DEFAULT_FIT: string
  export const DEFAULT_OPACITY: number
  export const STORAGE_KEY: string
  export function fetchWallpapers(opts?: { apiBase?: string; refresh?: boolean; signal?: AbortSignal }): Promise<{
    ok: boolean
    available: boolean
    count: number
    items: WallpaperItem[]
    error?: string
    [key: string]: unknown
  }>
  export function itemUrl(item: WallpaperItem, apiBase?: string): string
  export function itemPreviewUrl(item: WallpaperItem, apiBase?: string): string
  export function withBase(url: string, apiBase?: string): string
  export function kindFromUrl(url: string): string
  export function findActive(items?: WallpaperItem[]): WallpaperItem | null
  export function mediavaultStorage(apiBase?: string): WallpaperStorage
  export function localStorageStorage(key?: string): WallpaperStorage

  export class WallpaperEngine {
    constructor(opts?: WallpaperEngineOptions)
    readonly state: WallpaperState
    readonly apiBase: string
    subscribe(fn: (state: WallpaperState) => void): () => void
    snapshot(): WallpaperState
    whenReady(): Promise<WallpaperState>
    restore(): Promise<WallpaperState>
    apply(
      target: WallpaperItem | { url?: string; kind?: string; id?: string } | string | null,
      opts?: { fit?: string; opacity?: number; persist?: boolean },
    ): WallpaperState
    setStyle(style: { fit?: string; opacity?: number }, opts?: { persist?: boolean }): WallpaperState
    persistNow(): Promise<void>
    clear(): Promise<WallpaperState>
  }
}

declare module '@platform/wallpaper_engine/wallpaper-picker.js' {
  import type { WallpaperEngine, WallpaperItem } from '@platform/wallpaper_engine/wallpaper-engine.js'
  export interface PickerHandle {
    refresh(): Promise<void>
    destroy(): void
  }
  export function mountWallpaperPicker(
    container: Element | string,
    opts?: {
      engine: WallpaperEngine
      apiBase?: string
      items?: WallpaperItem[] | null
      fallbackItems?: WallpaperItem[] | null
    },
  ): PickerHandle
}

declare module '@platform/wallpaper_engine/wallpaper.css'
declare module '@platform/glass/glass.css'
