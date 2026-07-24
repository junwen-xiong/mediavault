import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory('/app/'),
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
router.beforeEach((to, _from, next) => {
  const authed = localStorage.getItem('mv_authed') === '1'
  if (to.name !== 'login' && !authed) {
    next({ name: 'login' })
  } else if (to.name === 'login' && authed) {
    next({ name: 'home' })
  } else {
    next()
  }
})

export default router
