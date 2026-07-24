import api from './client'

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

export async function updateTagColor(name: string, color: string): Promise<void> {
  await api.post('/tags/color', { name, color })
}
