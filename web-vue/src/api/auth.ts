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

export async function loadWallpaper(): Promise<{ url: string; fit: string; opacity: number }> {
  const { data } = await api.get('/wallpaper')
  return data
}
export async function saveWallpaper(url: string, fit: string, opacity: number): Promise<void> {
  await api.post('/wallpaper', { url, fit, opacity })
}
