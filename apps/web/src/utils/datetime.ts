/** 日期统一格式：YYYY-MM-DD HH:mm（本地时区）。 */

const EMPTY = '—'

function pad(value: number): string {
  return value < 10 ? `0${value}` : String(value)
}

function parseInput(input: string | number | Date | null | undefined): Date | null {
  if (input === null || input === undefined || input === '') return null
  if (input instanceof Date) return Number.isNaN(input.getTime()) ? null : input
  if (typeof input === 'number') {
    // 秒级时间戳兼容
    const ms = input < 1e12 ? input * 1000 : input
    const date = new Date(ms)
    return Number.isNaN(date.getTime()) ? null : date
  }
  // 后端可能给 "2026-12-19T09:00:00"（无时区）/"2026-12-19 09:00:00"
  const normalized = input.includes('T') || input.includes(' ') ? input : input.length === 10 ? `${input}T00:00:00` : input
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

/** `2026-12-19 09:07` */
export function formatDateTime(input: string | number | Date | null | undefined): string {
  const date = parseInput(input)
  if (!date) return EMPTY
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** `2026-12-19` */
export function formatDate(input: string | number | Date | null | undefined): string {
  const date = parseInput(input)
  if (!date) return EMPTY
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 相对时间：刚刚 / 3 分钟前 / 2 小时前 / 昨天 / 3 天前 */
export function formatRelative(input: string | number | Date | null | undefined): string {
  const date = parseInput(input)
  if (!date) return EMPTY
  const diff = Date.now() - date.getTime()
  if (diff < 0) return formatDateTime(date)
  const minute = 60 * 1000
  const hour = 60 * minute
  const day = 24 * hour
  if (diff < minute) return '刚刚'
  if (diff < hour) return `${Math.floor(diff / minute)} 分钟前`
  if (diff < day) return `${Math.floor(diff / hour)} 小时前`
  if (diff < 2 * day) return '昨天'
  if (diff < 30 * day) return `${Math.floor(diff / day)} 天前`
  return formatDate(date)
}

/** 毫秒耗时：842 ms / 1.4 s */
export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return EMPTY
  if (ms < 1000) return `${Math.round(ms)} ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`
  const minutes = Math.floor(ms / 60_000)
  const seconds = Math.round((ms % 60_000) / 1000)
  return `${minutes} 分 ${seconds} 秒`
}

/** 作业耗时：finished_at - created_at */
export function jobDuration(createdAt: string | null, finishedAt: string | null): string {
  const start = parseInput(createdAt)
  if (!start) return EMPTY
  const end = finishedAt ? parseInput(finishedAt) : new Date()
  if (!end) return EMPTY
  return formatDuration(Math.max(0, end.getTime() - start.getTime()))
}

export function nowIso(): string {
  return new Date().toISOString()
}

/** 供 mock / 展示用：把 Date 格式化成分钟级字符串 */
export function toMinuteString(date: Date): string {
  return formatDateTime(date)
}
