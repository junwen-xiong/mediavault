import api from './client'

// ── 视频 ──
export interface VideoItem {
  id: string; md5: string; path: string; filename: string
  file_size: number; size_mb: string; duration_min: number; duration_str: string
  vcodec?: string; acodec?: string; width?: number; height?: number
  thumb_url: string; ext: string; hash: string
  tags_list: string[]; tags_str: string; is_fav: boolean
  added_at?: string; notes?: string
}
export interface VideoListParams {
  page?: number; limit?: number; search?: string; tags?: string
  sort?: string; fav?: string; dur_min?: string; dur_max?: string
}
export interface VideoListRes { total: number; page: number; page_size: number; items: VideoItem[] }

export async function fetchVideos(params: VideoListParams = {}): Promise<VideoListRes> {
  const { data } = await api.get('/videos', { params })
  return data
}

export interface VideoDetail extends VideoItem {
  prev_vid: string; next_vid: string
  pos_info: { pos: number; total: number; has_prev: boolean; has_next: boolean } | null
  playlist: { id: string; filename: string }[]
  cat_recs: Record<string, VideoItem[]>
  series_name: string
  file_exists: boolean; is_video: boolean
}
export async function fetchVideoDetail(vid: string, params: Record<string, string> = {}): Promise<VideoDetail> {
  const { data } = await api.get(`/video/${vid}`, { params })
  return data
}

export async function retagVideo(vid: string, tags: string[]): Promise<void> {
  await api.post(`/video/${vid}/retag`, { tags })
}
