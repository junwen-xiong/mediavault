import api from './client'

export type WeKind = 'scene' | 'video' | 'web' | 'picture'

export interface WeItem {
  id: string
  title: string
  type: string
  kind: WeKind
  preview: boolean
  preview_ext: string
  active: boolean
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

export const KIND_LABEL: Record<WeKind, string> = {
  scene: '场景',
  video: '视频',
  web: '网页',
  picture: '图片',
}

/** 壁纸清单（后端 TTL 缓存 60s，刷新按钮会先清缓存） */
export async function listWallpapers(refresh = false): Promise<WeList> {
  const { data } = await api.get<WeList>('/we/list', { params: refresh ? { refresh: 1 } : undefined })
  return data
}

/** 壁纸在页面里使用的地址：视频走 <video>，网页走 <iframe>，其余走 CSS 背景 */
export function itemUrl(it: WeItem): string {
  if (it.kind === 'video') return `/api/we/video/${it.id}.mp4`
  if (it.kind === 'web') return `/api/we/web/${it.id}/`
  return `/api/we/preview/${it.id}`
}

/** 当前背景是否就是这张壁纸 */
export function isCurrent(bgImage: string, it: WeItem): boolean {
  return bgImage === itemUrl(it)
}
