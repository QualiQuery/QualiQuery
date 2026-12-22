import { computed, ref } from 'vue'

import { defineStore } from 'pinia'

import { ApiError, authApi, getToken, setToken } from '@/api'
import type { AuthUser } from '@/api/types'

/**
 * 登录态。
 *
 * 后端可能完全没启用认证（`/api/auth/me` 返回 enabled:false），这时前端
 * 不做任何门禁；启用时 401 由 api/client 统一清理并跳登录页。
 */
export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const enabled = ref(false)
  const user = ref<AuthUser | null>(null)
  const loading = ref(false)
  const loaded = ref(false)
  /** 后端不可达 / 登录过期等展示用原因 */
  const lastError = ref<string | null>(null)

  let inflight: Promise<void> | null = null

  const isAuthenticated = computed(() => !enabled.value || user.value !== null)

  async function refreshSession(): Promise<void> {
    loading.value = true
    try {
      const me = await authApi.me()
      enabled.value = me.enabled
      user.value = me.user
      lastError.value = null
      if (!me.enabled) {
        // 未启用认证：清掉历史 token，避免带着废 token 打其它接口
        setToken(null)
        token.value = null
      }
    } catch (error) {
      if (error instanceof ApiError && error.code === 401) {
        enabled.value = true
        user.value = null
        setToken(null)
        token.value = null
        lastError.value = '登录已过期，请重新登录'
      } else {
        // 后端不可达时不挡界面：布局层会显示「后端未连接」，页面自己处理空态
        enabled.value = false
        user.value = null
        lastError.value = error instanceof ApiError ? error.message : '无法连接后端服务'
      }
    } finally {
      loading.value = false
      loaded.value = true
    }
  }

  /** 路由守卫用：整个会话只查一次 /api/auth/me（并发导航共享同一次请求） */
  async function ensureLoaded(): Promise<void> {
    if (loaded.value) return
    if (inflight) return inflight
    inflight = refreshSession().finally(() => {
      inflight = null
    })
    return inflight
  }

  async function login(username: string, password: string): Promise<void> {
    loading.value = true
    try {
      const response = await authApi.login({ username: username.trim(), password })
      setToken(response.token)
      token.value = response.token
      user.value = response.user
      enabled.value = true
      loaded.value = true
      lastError.value = null
    } catch (error) {
      lastError.value = error instanceof ApiError ? error.message : '登录失败'
      throw error
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {
    try {
      await authApi.logout()
    } catch {
      /* 后端不可达也要允许本地登出 */
    }
    clear()
  }

  /** 清理本地登录态；enabled 保持 true，让守卫继续要求登录 */
  function clear(): void {
    setToken(null)
    token.value = null
    user.value = null
    loaded.value = true
  }

  return {
    token,
    enabled,
    user,
    loading,
    loaded,
    lastError,
    isAuthenticated,
    ensureLoaded,
    refreshSession,
    login,
    logout,
    clear,
  }
})
