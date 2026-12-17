import { MV_BASE } from './client'
import {
  fetchWallpapers,
  itemUrl as sharedItemUrl,
  withBase,
  KIND_LABEL as SHARED_KIND_LABEL,
} from '@platform/wallpaper_engine/wallpaper-engine.js'

export type WeKind = 'scene' | 'video' | 'web' | 'picture'

export interface WeItem {
  id: string
  title: string
  type: string
  kind: WeKind
  preview: boolean
  preview_ext: string
  active: boolean
  /** 宿主给的高清地址（场景壁纸为 /api/we/cover/{id}）；没有则退回 itemUrl 规则 */
  url?: string
  preview_url?: string
}

export interface WeList {
  ok: boolean
  available: boolean
  steam?: string
  workshop?: string
  we_root?: string
  count: number
  items: WeItem[]
  error?: string
}

export const KIND_LABEL = SHARED_KIND_LABEL as Record<WeKind, string>

/** 壁纸清单（走公共库 fetchWallpapers；后端 TTL 缓存 60s，刷新按钮会先清缓存） */
export async function listWallpapers(refresh = false): Promise<WeList> {
  return (await fetchWallpapers({ apiBase: MV_BASE, refresh })) as unknown as WeList
}

/** 壁纸在页面里使用的地址：优先宿主给的 url（如场景高清 cover），否则按 kind 规则拼 */
export function itemUrl(it: WeItem): string {
  return it.url ? withBase(it.url, MV_BASE) : sharedItemUrl(it, MV_BASE)
}

/** 当前背景是否就是这张壁纸 */
export function isCurrent(bgImage: string, it: WeItem): boolean {
  return bgImage === itemUrl(it)
}
