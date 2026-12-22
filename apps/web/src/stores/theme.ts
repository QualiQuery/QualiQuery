import { computed, ref, watch } from 'vue'

import { darkTheme, type GlobalTheme } from 'naive-ui'
import { defineStore } from 'pinia'

import { applyThemeVars, buildThemeOverrides } from '@/styles/theme'

export type ThemeMode = 'system' | 'light' | 'dark'

const STORAGE_KEY = 'qq.theme'

/** 深色为默认：没有存过偏好时直接进暗色，浅色可作为选项（或跟随系统）。 */
const DEFAULT_MODE: ThemeMode = 'dark'

function readStoredMode(): ThemeMode {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw === 'light' || raw === 'dark' || raw === 'system') return raw
  } catch {
    /* ignore */
  }
  return DEFAULT_MODE
}

function prefersDark(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return true
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

/**
 * 首帧前的解析结果，供 main.ts 在挂载前调用 applyThemeVars()。
 * 这里不碰 pinia：挂载前的设置先后顺序不能依赖 store 初始化。
 */
export function resolveInitialDark(): boolean {
  const mode = readStoredMode()
  if (mode === 'dark') return true
  if (mode === 'light') return false
  return prefersDark()
}

/**
 * 主题：默认暗色，可切浅色或跟随系统，持久化到 localStorage。
 * 系统色由 App.vue 通过 naive-ui 的 useOsTheme 灌进来（store 里不碰媒体查询，
 * 避免在组件外调用生命周期 composable）。
 */
export const useThemeStore = defineStore('theme', () => {
  const mode = ref<ThemeMode>(readStoredMode())
  const osDark = ref(false)

  const isDark = computed(() => (mode.value === 'system' ? osDark.value : mode.value === 'dark'))
  const scheme = computed<'light' | 'dark'>(() => (isDark.value ? 'dark' : 'light'))
  const theme = computed<GlobalTheme | null>(() => (isDark.value ? darkTheme : null))
  const themeOverrides = computed(() => buildThemeOverrides(scheme.value))

  const modeLabel = computed(() =>
    mode.value === 'system' ? '跟随系统' : mode.value === 'dark' ? '暗色模式' : '浅色模式',
  )

  function setMode(next: ThemeMode): void {
    mode.value = next
    try {
      localStorage.setItem(STORAGE_KEY, next)
    } catch {
      /* ignore */
    }
  }

  function setOsDark(value: boolean): void {
    if (osDark.value !== value) osDark.value = value
  }

  /** 头部按钮：暗色 → 浅色 → 跟随系统 → 暗色 */
  function cycle(): void {
    setMode(mode.value === 'dark' ? 'light' : mode.value === 'light' ? 'system' : 'dark')
  }

  watch(
    scheme,
    (value) => {
      applyThemeVars(value)
      if (typeof document !== 'undefined') {
        document.body.classList.toggle('qq-dark', value === 'dark')
      }
    },
    { immediate: true },
  )

  return { mode, osDark, isDark, scheme, theme, themeOverrides, modeLabel, setMode, setOsDark, cycle }
})
