import api from './client'

// ── 首页 ──
export interface HomeData {
  video_count: number; image_count: number
  recent_videos: RecentVideo[]; recent_albums: RecentAlbum[]
  lib_path: string
}
export interface RecentVideo {
  id: string; filename: string; has_thumb: boolean
  duration_str: string; thumb_url: string; is_fav: boolean
}
export interface RecentAlbum {
  id: string; name: string; has_cover: boolean
  image_count: number; thumb_url: string; is_fav: boolean
}
export async function fetchHome(): Promise<HomeData> {
  const { data } = await api.get('/home')
  return data
}
