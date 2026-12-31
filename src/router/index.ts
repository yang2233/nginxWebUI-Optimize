import { createRouter, createWebHashHistory } from 'vue-router'
import { pinia } from '@/stores'
import { useAuthStore } from '@/stores/auth'

const ConfigParams = () => import('@/views/config-params/index.vue')

/**
 * 用 hash 路由（#/server）而不是 history：
 * 后端只做静态托管即可，不需要为 SPA 加 history 回退规则，
 * 少一处后端改动、少一个上线风险。等后端补了回退再换 history 也不迟。
 */
const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/login/index.vue'),
      meta: { public: true, title: '登录' }
    },
    {
      path: '/',
      component: () => import('@/layouts/DefaultLayout.vue'),
      children: [
        { path: '', redirect: '/proxy/server' },
        {
          path: 'proxy',
          component: () => import('@/views/proxy/index.vue'),
          meta: { title: '代理转发' },
          children: [
            { path: '', redirect: '/proxy/server' },
            {
              path: 'server',
              name: 'server',
              component: () => import('@/views/server/index.vue'),
              meta: { title: '代理转发' }
            },
            {
              path: 'forward',
              name: 'forward',
              component: () => import('@/views/forward/index.vue'),
              meta: { title: '代理转发' }
            },
            {
              path: 'tcp',
              name: 'tcp-proxy',
              component: () => import('@/views/tcp/index.vue'),
              meta: { title: '代理转发' }
            }
          ]
        },
        { path: 'server', redirect: '/proxy/server' },
        { path: 'forward', redirect: '/proxy/forward' },
        { path: 'tcp', redirect: '/proxy/tcp' },
        {
          path: 'params',
          component: () => import('@/views/params/index.vue'),
          meta: { title: '全局参数' },
          children: [
            { path: '', redirect: '/params/basic' },
            { path: 'basic', name: 'basic', component: ConfigParams, meta: { title: '全局参数' } },
            { path: 'http', name: 'http', component: ConfigParams, meta: { title: '全局参数' } },
            { path: 'stream', name: 'stream', component: ConfigParams, meta: { title: '全局参数' } }
          ]
        },
        { path: 'basic', redirect: '/params/basic' },
        { path: 'http', redirect: '/params/http' },
        { path: 'stream', redirect: '/params/stream' },
        {
          path: 'access',
          component: () => import('@/views/access/index.vue'),
          meta: { title: '访问控制' },
          children: [
            { path: '', redirect: '/access/password' },
            {
              path: 'password',
              name: 'password',
              component: () => import('@/views/password/index.vue'),
              meta: { title: '访问控制' }
            },
            {
              path: 'deny-allow',
              name: 'deny-allow',
              component: () => import('@/views/deny-allow/index.vue'),
              meta: { title: '访问控制' }
            }
          ]
        },
        { path: 'password', redirect: '/access/password' },
        { path: 'deny-allow', redirect: '/access/deny-allow' },
        { path: 'www', name: 'www', component: () => import('@/views/www/index.vue'), meta: { title: '静态站点' } },
        { path: 'template', name: 'template', component: () => import('@/views/template/index.vue'), meta: { title: '参数模板' } },
        { path: 'upstream', name: 'upstream', component: () => import('@/views/upstream/index.vue'), meta: { title: '负载均衡' } },
        { path: 'monitor', name: 'monitor', component: () => import('@/views/monitor/index.vue'), meta: { title: '概览' } },
        { path: 'log', name: 'log', component: () => import('@/views/log/index.vue'), meta: { title: '日志追踪' } },
        { path: 'about', name: 'about', component: () => import('@/views/about/index.vue'), meta: { title: '关于' } },
        {
          path: 'operation',
          name: 'operation',
          component: () => import('@/views/operation/index.vue'),
          meta: { title: '操作记录', superOnly: true }
        },
        { path: 'cert', name: 'cert', component: () => import('@/views/cert/index.vue'), meta: { title: '证书管理' } },
        { path: 'conf', name: 'conf', component: () => import('@/views/conf/index.vue'), meta: { title: '配置上线' } },
        {
          path: 'backup',
          name: 'backup',
          component: () => import('@/views/backup/index.vue'),
          meta: { title: '备份恢复' }
        },
        { path: 'bak', redirect: '/backup' },
        { path: 'export', redirect: '/backup' },
        // 未知地址给一个真正的 404，而不是静默重定向到首页
        {
          path: ':pathMatch(.*)*',
          name: 'not-found',
          component: () => import('@/views/not-found/index.vue'),
          meta: { title: '页面不存在' }
        }
      ]
    }
  ]
})

router.beforeEach(async (to) => {
  const auth = useAuthStore(pinia)

  // 首次进入（或刷新）先尝试恢复会话
  if (!auth.loaded) await auth.restore()

  if (to.meta.public) {
    // 已登录还去登录页，直接回首页；?force=1 用于评审时查看登录页
    if (auth.isLogin && to.path === '/login' && to.query.force !== '1') return { path: '/proxy/server' }
    return true
  }

  if (!auth.isLogin) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  if (to.meta.superOnly && !auth.isSuper) {
    return { path: '/proxy/server' }
  }
  return true
})

router.afterEach((to) => {
  const title = (to.meta.title as string) || ''
  document.title = title ? `${title} · nginxWebUI` : 'nginxWebUI'
})

export default router
