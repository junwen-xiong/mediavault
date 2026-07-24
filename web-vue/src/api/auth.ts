import api from './client'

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

export interface WallpaperItem { id: string; name: string; preview: string; video?: string | null }
export async function fetchWallpapers(): Promise<WallpaperItem[]> {
  const { data } = await api.get('/wallpapers')
  return data.wallpapers || []
}
