import api from './client'

// ── 系列 ──
export interface SeriesInfo {
  name: string; video_count: number; image_count: number; total: number
  thumbs?: string[]; item_type?: string
}
export async function fetchSeries(type?: string): Promise<SeriesInfo[]> {
  const params: Record<string, string> = {}
  if (type) params.type = type
  const { data } = await api.get('/series', { params })
  return data.series || []
}

export interface SeriesDetailItem {
  item_id: string; item_type: string; sort_order: number; ep_num: number
  name: string; link: string; thumb: string; info: string; size: string
}
export interface SeriesDetail { name: string; items: SeriesDetailItem[]; total: number }
export async function fetchSeriesDetail(name: string, type?: string): Promise<SeriesDetail> {
  const params: Record<string, string> = {}
  if (type) params.type = type
  const { data } = await api.get(`/series/${encodeURIComponent(name)}`, { params })
  return data
}

export async function addAlbumToSeries(seriesName: string, albumId: string): Promise<boolean> {
  const { data } = await api.post('/series/add_album', { series_name: seriesName, album_id: albumId })
  return data.ok === true
}

export async function fetchAlbumSeries(aid: string): Promise<string[]> {
  const { data } = await api.get(`/album/${aid}/series`)
  return data.series || []
}
