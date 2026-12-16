import { defineComponent } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

import { pinia } from '@/stores'
import { useAuthStore } from '@/stores/auth'

const RouteRedirectPlaceholder = defineComponent({
  name: 'RouteRedirectPlaceholder',
  render: () => null,
})

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'root',
    component: RouteRedirectPlaceholder,
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true, code: 'P0', title: '统一身份登录', screenMode: 'interactive', degradation: 'operable' },
  },
  {
    path: '/admin/dashboard',
    name: 'dashboard',
    component: () => import('@/views/Dashboard.vue'),
    meta: {
      code: 'P1',
      title: '管理员总览',
      roles: ['equipment_manager'],
      screenMode: 'static',
      degradation: 'readonly',
    },
  },
  {
    path: '/admin/assets',
    name: 'assets',
    component: () => import('@/views/Assets.vue'),
    meta: {
      code: 'P2',
      title: '资产台账',
      roles: ['equipment_manager'],
      screenMode: 'static',
      degradation: 'readonly',
    },
  },
  {
    path: '/admin/assets/:code',
    name: 'asset-history',
    component: () => import('@/views/AssetHistory.vue'),
    meta: {
      code: 'P5',
      title: '设备履历',
      roles: ['equipment_manager'],
      screenMode: 'static',
      degradation: 'readonly',
    },
  },
  {
    path: '/admin/review',
    name: 'review',
    component: () => import('@/views/Review.vue'),
    meta: {
      code: 'P3',
      title: '项目审批',
      roles: ['equipment_manager'],
      screenMode: 'interactive',
      degradation: 'readonly',
    },
  },
  {
    path: '/admin/inspect',
    name: 'inspect',
    component: () => import('@/views/Inspect.vue'),
    meta: {
      code: 'P4',
      title: '归还验收',
      roles: ['equipment_manager'],
      screenMode: 'interactive',
      degradation: 'operable',
    },
  },
  {
    path: '/admin/handover',
    name: 'handover',
    component: () => import('@/views/Handover.vue'),
    meta: {
      code: 'P9',
      title: '出库交接',
      // Lead access is read-only (05 A.11); the screen hides every state-changing control.
      roles: ['equipment_manager', 'member'],
      screenMode: 'interactive',
      degradation: 'operable',
    },
  },
  {
    path: '/admin/users',
    name: 'users',
    component: () => import('@/views/Users.vue'),
    meta: {
      code: 'P10',
      title: '账号与角色管理',
      roles: ['system_admin'],
      screenMode: 'static',
      degradation: 'desktop',
    },
  },
  {
    path: '/projects',
    name: 'projects',
    component: () => import('@/views/Projects.vue'),
    meta: {
      code: 'P6',
      title: '项目工作台',
      roles: ['equipment_manager', 'member'],
      screenMode: 'interactive',
      degradation: 'readonly',
    },
  },
  {
    path: '/projects/new',
    name: 'project-new',
    component: () => import('@/views/Apply.vue'),
    meta: {
      code: 'P7',
      title: '项目立项与设备填报',
      roles: ['equipment_manager', 'member'],
      screenMode: 'light',
      degradation: 'desktop',
    },
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: RouteRedirectPlaceholder,
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const auth = useAuthStore(pinia)
  if (!auth.hydrated) {
    await auth.bootstrapSession()
  }
  if (to.meta.public) return true
  if (auth.bootstrapError) return true
  if (!auth.isAuthenticated) {
    return to.name === 'root' || to.name === 'not-found'
      ? { name: 'login' }
      : { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'root' || to.name === 'not-found') {
    return auth.defaultRoute
  }
  const roles = to.meta.roles
  if (roles && auth.role && !roles.includes(auth.role)) {
    return auth.defaultRoute
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · GearFlow` : 'GearFlow'
  // #main is the only scroll container; reset it on navigation.
  const main = document.getElementById('main')
  if (main) main.scrollTop = 0
})

export default router
