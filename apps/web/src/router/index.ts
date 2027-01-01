import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { setUnauthorizedHandler } from '@/api'
import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    /** 浏览器标题与顶栏标题 */
    title?: string
    /** 无需登录即可访问 */
    public?: boolean
  }
}

/**
 * 双入口信息架构：
 * - 一键全查 `/entity`（默认入口）：只给一个名字，后端并行打满所有口径；
 * - 机构速查 `/quick`：先选主管部门，再单条同步查；
 * - 工作台 `/console`：作业 + SSE、批量、多源聚合。
 *
 * 迁移说明：查询台从 `/` 搬到 `/console`，旧路径 `/` 与 `/query` 一律重定向到
 * `/quick`，避免用户收藏失效。
 */
const routes: RouteRecordRaw[] = [
  {
    path: '/demo',
    name: 'demo',
    component: () => import('@/pages/DemoPage.vue'),
    meta: { title: '离线示例 · Offline demo', public: true },
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('@/pages/LoginPage.vue'),
    meta: { title: '登录', public: true },
  },
  {
    path: '/',
    component: () => import('@/layouts/DefaultLayout.vue'),
    children: [
      // 默认入口：一键全查（产品主入口，比单条速查更重要）
      { path: '', redirect: { name: 'entity-lookup' } },
      { path: 'query', redirect: { name: 'quick' } },
      {
        path: 'entity',
        name: 'entity-lookup',
        component: () => import('@/pages/EntityPage.vue'),
        meta: { title: '一键全查' },
      },
      {
        path: 'quick',
        name: 'quick',
        component: () => import('@/pages/QuickHomePage.vue'),
        meta: { title: '机构速查' },
      },
      {
        path: 'quick/:institutionId',
        name: 'quick-institution',
        component: () => import('@/pages/QuickQueryPage.vue'),
        props: true,
        meta: { title: '单条速查' },
      },
      // 工作台：原查询台
      {
        path: 'console',
        name: 'console',
        component: () => import('@/pages/QueryPage.vue'),
        meta: { title: '查询台' },
      },
      {
        // 主体档案：`/entity` 让给一键全查后，详情保留在子路径上
        path: 'entity/:key',
        name: 'entity',
        component: () => import('@/components/entity/EntityDetailView.vue'),
        props: true,
        meta: { title: '主体详情' },
      },
      {
        path: 'jobs',
        name: 'jobs',
        component: () => import('@/pages/JobsPage.vue'),
        meta: { title: '任务队列' },
      },
      {
        path: 'history',
        name: 'history',
        component: () => import('@/pages/HistoryPage.vue'),
        meta: { title: '查询历史' },
      },
      {
        path: 'sources',
        name: 'sources',
        component: () => import('@/pages/SourcesPage.vue'),
        meta: { title: '数据源' },
      },
      {
        path: 'settings',
        name: 'settings',
        component: () => import('@/pages/SettingsPage.vue'),
        meta: { title: '设置' },
      },
      {
        path: ':pathMatch(.*)*',
        name: 'not-found',
        component: () => import('@/pages/NotFoundPage.vue'),
        meta: { title: '页面不存在' },
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior(_to, _from, savedPosition) {
    return savedPosition ?? { top: 0 }
  },
})

router.beforeEach(async (to) => {
  // 演示只挂载虚构的本地报告，不能借 demo 参数打开实际查询页。
  if (to.name === 'demo') return true
  if (to.name === 'entity-lookup' && to.query.demo === '1') {
    return { name: 'demo', query: { demo: '1', lang: to.query.lang === 'en' ? 'en' : undefined } }
  }
  const auth = useAuthStore()

  if (to.meta.public) {
    // 已登录再访问登录页：直接回默认入口（或回跳转前页面）
    if (auth.enabled && auth.user) {
      const redirect = typeof to.query.redirect === 'string' ? to.query.redirect : '/quick'
      return redirect.startsWith('/') ? redirect : '/quick'
    }
    return true
  }

  await auth.ensureLoaded()
  if (auth.enabled && !auth.user) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  return true
})

router.afterEach((to) => {
  const title = to.meta.title ? `${to.meta.title} · QualiQuery` : 'QualiQuery · 资质查询'
  document.title = title
})

// 401 统一处理：清登录态 + 跳登录页，保留 redirect 以便登回来
setUnauthorizedHandler(() => {
  const auth = useAuthStore()
  auth.clear()
  const current = router.currentRoute.value
  if (current.name !== 'login') {
    void router.replace({ name: 'login', query: { redirect: current.fullPath } })
  }
})

export default router
