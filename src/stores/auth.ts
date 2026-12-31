import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, base64Twice, MOCK } from '@/api/client'
import type { Admin } from '@/api/types'
import { mockAdmin } from '@/api/mock'

export const useAuthStore = defineStore('auth', () => {
  // mock 模式下直接给一个登录态，方便不启后端就能看页面
  const admin = ref<Admin | null>(MOCK ? { ...mockAdmin } : null)
  /** 是否已经尝试过恢复会话（避免每次路由跳转都请求 whoAmI） */
  const loaded = ref(MOCK)

  const isLogin = computed(() => admin.value !== null)
  const isSuper = computed(() => admin.value?.type === 0)

  /**
   * 刷新页面后恢复登录态：后端 session 还在，但前端内存没了。
   * 对应新增的 GET /adminPage/login/whoAmI。
   */
  async function restore(): Promise<void> {
    if (loaded.value) return
    try {
      const result = await api.post<Admin>('/adminPage/login/whoAmI')
      admin.value = result ?? null
    } catch {
      admin.value = null
    } finally {
      loaded.value = true
    }
  }

  /**
   * 登录：旧后端要求 name/pass/code 都是"两次 Base64"，
   * 且 code 必须是 session 里存的图形验证码。
   */
  async function login(payload: {
    name: string
    pass: string
    code: string
    captchaId?: string
  }): Promise<void> {
    const result = await api.post<Admin>('/adminPage/login/login', {
      name: base64Twice(payload.name),
      pass: base64Twice(payload.pass),
      code: base64Twice(payload.code),
      captchaId: payload.captchaId ?? ''
    })
    // 后端会返回完整 Admin，前端只留必要字段，避免敏感值进入内存与 devtools。
    admin.value = {
      id: result.id,
      name: result.name,
      descr: result.descr,
      type: result.type
    }
    loaded.value = true
  }

  async function logout(): Promise<void> {
    try {
      await api.post('/adminPage/login/loginOut')
    } catch {
      // 后端登出失败也要清本地状态
    }
    admin.value = null
    loaded.value = true
  }

  /** 管理员数量：0 表示首次启动，登录页要引导创建管理员 */
  async function adminCount(): Promise<number> {
    try {
      return Number(await api.post<number>('/adminPage/login/getAdminCount'))
    } catch {
      return 1
    }
  }

  /** 首次启动创建管理员，成功后后端直接建立会话 */
  async function initAdmin(payload: { name: string; pass: string }): Promise<void> {
    const result = await api.post<Admin>('/adminPage/login/addAdmin', {
      name: payload.name,
      pass: payload.pass
    })
    admin.value = {
      id: result.id,
      name: result.name,
      descr: result.descr,
      type: result.type
    }
    loaded.value = true
  }

  return { admin, loaded, isLogin, isSuper, restore, login, logout, adminCount, initAdmin }
})
