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

export default api
