import { createRouter, createWebHistory } from 'vue-router'
import api from '@/api/client'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    return { top: 0 }
  },
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { hideTopbar: true, noParticles: false, particleCount: 200 },
    },
    {
      path: '/',
      name: 'home',
      component: () => import('@/views/HomeView.vue'),
      meta: { particleCount: 50 },
    },
    {
      path: '/video',
      name: 'video-list',
      component: () => import('@/views/VideoListView.vue'),
      meta: { particleCount: 40 },
    },
    {
      path: '/video/:vid',
      name: 'video-detail',
      component: () => import('@/views/VideoDetailView.vue'),
      meta: { hideTopbar: true, noParticles: true },
    },
    {
      path: '/download',
      name: 'download',
      component: () => import('@/views/DownloadView.vue'),
      meta: { particleCount: 40 },
    },
    {
      path: '/image',
      name: 'album-list',
      component: () => import('@/views/AlbumListView.vue'),
      meta: { particleCount: 40 },
    },
    {
      path: '/image/:aid',
      name: 'album-detail',
      component: () => import('@/views/AlbumDetailView.vue'),
      meta: { particleCount: 0 },
    },
    {
      path: '/image/:aid/gallery',
      name: 'album-gallery',
      component: () => import('@/views/AlbumGalleryView.vue'),
      meta: { hideTopbar: true, noParticles: true },
    },
    {
      path: '/series',
      name: 'series-list',
      component: () => import('@/views/SeriesListView.vue'),
      meta: { particleCount: 40 },
    },
    {
      path: '/series/:name',
      name: 'series-detail',
      component: () => import('@/views/SeriesDetailView.vue'),
      meta: { particleCount: 20 },
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
    },
  ],
})

// 路由守卫 — 未登录跳转 /login
// 控制台网关已挡在门口（未登录控制台根本到不了本服务），这里再问一次后端：
// 走的是控制台 SSO 放行时的 /api/session，不再依赖 localStorage 里可能过期的标记。
let sessionProbed = false
router.beforeEach(async (to) => {
  let authed = localStorage.getItem('mv_authed') === '1'
  if (!sessionProbed) {
    sessionProbed = true
    try {
      const { data } = await api.get('/session')
      authed = !!data?.authed
      if (authed) localStorage.setItem('mv_authed', '1')
      else localStorage.removeItem('mv_authed')
    } catch {
      /* 探针失败（控制台不可用）时保持原状态，密码兜底仍可用 */
    }
  }
  if (to.name !== 'login' && !authed) {
    return { name: 'login' }
  }
  if (to.name === 'login' && authed) {
    return { name: 'home' }
  }
  return true
})

export default router
