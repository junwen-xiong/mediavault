import axios from 'axios'

/**
 * 部署前缀。控制台把本服务挂在 /mediavault/ 下（服务只绑 127.0.0.1），
 * 所以所有绝对地址都必须带前缀；`npm run dev` 时 VITE_BASE 默认仍是 /mediavault/。
 */
export const MV_BASE = (import.meta.env.BASE_URL || '/').replace(/\/$/, '')

const api = axios.create({
  baseURL: `${MV_BASE}/api`,
  timeout: 30000,
})

// 响应拦截 — 401 跳转登录
api.interceptors.response.use(
  r => r,
  err => {
    if (err.response?.status === 401) {
      localStorage.removeItem('mv_authed')
      const path = window.location.pathname
      // 登录态探针失败时不要强制跳转，交给路由守卫决定
      if (!path.includes('/login') && !String(err.config?.url || '').includes('/session')) {
        window.location.href = `${MV_BASE}/login`
      }
    }
    return Promise.reject(err)
  }
)

export default api
