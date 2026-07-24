import api from './client'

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
