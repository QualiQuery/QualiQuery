/**
 * 桌面客户端（Tauri）更新 API 的薄封装。
 *
 * Web 版页面里这些函数永远不会被调用（`isDesktopRuntime()` 为 false，
 * 「更新」tab 也只在 desktop profile 出现）；静态 import 不会访问 Tauri 运行时。
 */
import { invoke } from '@tauri-apps/api/core'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'

export function isDesktopRuntime(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
}

export interface DesktopUpdateInfo {
  currentVersion: string
  platform: string
  supported: boolean
  mirrors: string[]
}

export interface UpdateAttempt {
  id: string
  ok: boolean
  error: string | null
}

export interface UpdateCheckResult {
  available: boolean
  currentVersion: string
  version: string | null
  notes: string | null
  date: string | null
  source: string | null
  downloadHost: string | null
  attempts: UpdateAttempt[]
}

export interface UpdateProgress {
  phase: 'downloading' | 'verifying' | 'downloaded' | 'installing' | string
  source: string
  version: string
  downloaded: number
  total: number | null
  percent: number | null
}

export interface UpdateDownloadResult {
  version: string
  source: string
  size: number
}

export interface UpdateInstallResult {
  ok: boolean
  version: string
  restarting: boolean
}

export interface MirrorProbe {
  id: string
  label: string
  url: string
  ok: boolean
  latencyMs: number
  hasUpdate: boolean | null
  version: string | null
  error: string | null
}

export interface DesktopUpdateOptions {
  channel: string
  mirror: string
  endpoint: string
}

export const UPDATE_PROGRESS_EVENT = 'desktop-update-progress'

function message(error: unknown, fallback: string): string {
  if (typeof error === 'string' && error.trim()) return error.trim()
  if (error instanceof Error && error.message) return error.message
  return fallback
}

export const desktopUpdateApi = {
  info(): Promise<DesktopUpdateInfo> {
    return invoke<DesktopUpdateInfo>('desktop_update_info')
  },

  async check(options: DesktopUpdateOptions): Promise<UpdateCheckResult> {
    try {
      return await invoke<UpdateCheckResult>('desktop_update_check', { ...options })
    } catch (error) {
      throw new Error(message(error, '检查更新失败'))
    }
  },

  async download(options: DesktopUpdateOptions): Promise<UpdateDownloadResult> {
    try {
      return await invoke<UpdateDownloadResult>('desktop_update_download', { ...options })
    } catch (error) {
      throw new Error(message(error, '下载更新失败'))
    }
  },

  async install(): Promise<UpdateInstallResult> {
    try {
      return await invoke<UpdateInstallResult>('desktop_update_install')
    } catch (error) {
      throw new Error(message(error, '启动安装程序失败'))
    }
  },

  async probeMirrors(): Promise<MirrorProbe[]> {
    try {
      return await invoke<MirrorProbe[]>('desktop_update_probe_mirrors')
    } catch (error) {
      throw new Error(message(error, '探测更新源失败'))
    }
  },

  onProgress(handler: (progress: UpdateProgress) => void): Promise<UnlistenFn> {
    return listen<UpdateProgress>(UPDATE_PROGRESS_EVENT, (event) => handler(event.payload))
  },
}

/** 人类可读的字节数（1.2 MiB）。 */
export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KiB', 'MiB', 'GiB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(value >= 100 ? 0 : value >= 10 ? 1 : 2)} ${units[unit]}`
}