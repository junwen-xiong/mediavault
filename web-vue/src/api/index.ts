import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 响应拦截 — 401 跳转登录
api.interceptors.response.use(
  r => r,
  err => {
    if (err.response?.status === 401) {
      localStorage.removeItem('mv_authed')
      const path = window.location.pathname
      if (!path.includes('/login')) {
        window.location.href = '/app/login'
      }
    }
    return Promise.reject(err)
  }
)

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

// ── 图集 ──
export interface AlbumItem {
  id: string; name: string; fingerprint: string; hash: string
  image_count: number; file_size: number; size_mb: string
  cover?: string; cover_image_id?: number
  has_cover: boolean; thumb_url: string; filename: string
  tags_list: string[]; is_fav: boolean
}
export interface AlbumListParams {
  page?: number; limit?: number; search?: string; tags?: string; sort?: string
}
export interface AlbumListRes { total: number; page: number; page_size: number; items: AlbumItem[] }

export async function fetchAlbums(params: AlbumListParams = {}): Promise<AlbumListRes> {
  const { data } = await api.get('/albums', { params })
  return data
}

export interface AlbumDetail extends AlbumItem {
  path: string; images: string[]
  cat_recs: Record<string, AlbumItem[]>
  next_aid: string
  _images?: string[]
}
export async function fetchAlbumDetail(aid: string): Promise<AlbumDetail> {
  const { data } = await api.get(`/album/${aid}`)
  return data
}

export interface ImageFileItem {
  id: number; filename: string; sort_order: number
  width?: number; height?: number; file_size?: number
  thumb_path: string; thumb_status: number; image_status: number
}
export interface AlbumImagesRes { album_id: string; images: ImageFileItem[]; total: number }
export async function fetchAlbumImages(aid: string): Promise<AlbumImagesRes> {
  const { data } = await api.get(`/album/${aid}/images`)
  return data
}

export async function retagAlbum(aid: string, tags: string[]): Promise<void> {
  await api.post(`/album/${aid}/retag`, { tags })
}

export async function fetchNextAlbum(after: string, tags?: string): Promise<{
  aid: string; name: string; image_count: number; images: string[]
}> {
  const { data } = await api.get('/next_album', { params: { after, tags } })
  return data
}

// ── 标签 ──
export interface TagInfo { name: string; count: number; color?: string; icon?: string }
export async function fetchTags(): Promise<TagInfo[]> {
  const { data } = await api.get('/tags')
  return data.tags || []
}
export async function searchTags(q: string): Promise<TagInfo[]> {
  const { data } = await api.get('/tags/search', { params: { q } })
  return data.tags || []
}

// ── 收藏 ──
export async function toggleFavorite(hash: string): Promise<{ ok: boolean; favorite: boolean }> {
  const { data } = await api.post(`/favorite/${hash}`)
  return data
}

// ── 系列 ──
export interface SeriesInfo {
  name: string; video_count: number; image_count: number; total: number
  thumbs?: string[]; item_type?: string
}
export async function fetchSeries(): Promise<SeriesInfo[]> {
  const { data } = await api.get('/series')
  return data.series || []
}

export interface SeriesDetailItem {
  item_id: string; item_type: string; sort_order: number; ep_num: number
  name: string; link: string; thumb: string; info: string; size: string
}
export interface SeriesDetail { name: string; items: SeriesDetailItem[]; total: number }
export async function fetchSeriesDetail(name: string): Promise<SeriesDetail> {
  const { data } = await api.get(`/series/${encodeURIComponent(name)}`)
  return data
}

// ── 统计 ──
export async function fetchStats(): Promise<{
  total: number; by_tags: { name: string; count: number }[]; library_path: string
}> {
  const { data } = await api.get('/stats')
  return data
}

// ── 登录 ──
export async function loginApi(password: string): Promise<{ ok: boolean; error?: string }> {
  const { data } = await api.post('/login', { password })
  return data
}

export default api
