import api from './client'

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
