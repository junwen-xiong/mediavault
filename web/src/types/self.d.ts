// 自研公共库 D:\code\third_party\self 的模块声明（vite alias @self）

declare module '@self/wallpaper/wallpaper-engine.js' {
  export interface WallpaperItem {
    id?: string
    title?: string
    kind?: 'scene' | 'video' | 'web' | 'picture' | string
    preview?: boolean
    preview_ext?: string
    active?: boolean
    url?: string
    fallback?: boolean
  }
  export const KIND_LABEL: Record<string, string>
  export const FIT_LABEL: Record<string, string>
  export const DEFAULT_FIT: string
  export const DEFAULT_OPACITY: number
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
}

declare module '@self/ui/glass.css'
