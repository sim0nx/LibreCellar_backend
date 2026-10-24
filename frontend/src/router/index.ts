import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without logging in */
    public?: boolean
    admin?: boolean
    title?: string
  }
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    { path: '/', redirect: '/wines' },
    {
      path: '/wines',
      name: 'wines',
      component: () => import('@/views/WinesView.vue'),
      meta: { title: 'Wines' },
    },
    {
      path: '/wines/:id',
      name: 'wine',
      component: () => import('@/views/WineDetailView.vue'),
      props: true,
      meta: { title: 'Wine' },
    },
    {
      path: '/cellar',
      name: 'cellar',
      component: () => import('@/views/CellarView.vue'),
      meta: { title: 'Cellar' },
    },
    {
      path: '/merchants',
      name: 'merchants',
      component: () => import('@/views/MerchantsView.vue'),
      meta: { title: 'Merchants' },
    },
    {
      path: '/statistics',
      name: 'statistics',
      component: () => import('@/views/StatisticsView.vue'),
      meta: { title: 'Statistics' },
    },
    {
      path: '/grapes',
      name: 'grapes',
      component: () => import('@/views/GrapesView.vue'),
      meta: { title: 'Grapes' },
    },
    {
      path: '/sharing',
      name: 'sharing',
      component: () => import('@/views/SharingView.vue'),
      meta: { title: 'Sharing' },
    },
    {
      path: '/profile',
      name: 'profile',
      component: () => import('@/views/ProfileView.vue'),
      meta: { title: 'Profile' },
    },
    {
      path: '/admin/users',
      name: 'admin-users',
      component: () => import('@/views/admin/UsersView.vue'),
      meta: { admin: true, title: 'Users' },
    },
    { path: '/:pathMatch(.*)*', redirect: '/wines' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (to.meta.public) return true
  if (!(await auth.restore())) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.meta.admin && !auth.isAdmin) return { name: 'wines' }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · LibreCellar` : 'LibreCellar'
})

export default router
