/**
 * 统一 fetch 封装。
 *
 * - baseURL 取 `VITE_API_BASE`，留空 = 同源（生产单端口部署 / 开发代理）；
 * - 自动带 `Authorization: Bearer <token>`（localStorage）；
 * - 401 清 token 并触发 `setUnauthorizedHandler`（由 router 注册跳登录）；
 * - 所有非 2xx 统一抛 ApiError{code,message}；
 * - `VITE_USE_MOCK=1` 时改走 src/mock（动态 import，生产包里只会残留一个未加载的 chunk）。
 */
import type { ConfigValue } from './types'

export const API_BASE = (import.meta.env.VITE_API_BASE ?? '').replace(/\/+$/, '')

/** mock 模式：无后端也能看界面 */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK === '1'

const TOKEN_KEY = 'qq.token'

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'DELETE'

export interface ApiErrorPayload {
  code?: string | number
  message?: string
  detail?: string
  [key: string]: unknown
}

export class ApiError extends Error {
  readonly code: number
  /** 后端返回的原始错误体，便于界面展示细节 */
  readonly payload: unknown

  constructor(code: number, message: string, payload?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.payload = payload ?? null
  }

  /** 网络层错误（连不上后端），便于界面区分「后端没起」和「接口报错」 */
  get isNetworkError(): boolean {
    return this.code === 0
  }
}

let unauthorizedHandler: (() => void) | null = null

/** 由 router 注册：401 时清理登录态并跳 /login */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* localStorage 被禁用时降级为内存态，不影响本次会话 */
  }
}

export type QueryValue = string | number | boolean | null | undefined

export interface RequestOptions {
  query?: Record<string, QueryValue>
  body?: unknown
  signal?: AbortSignal
  /** 超时毫秒，默认 30s（查询类可能更久，可单独放宽） */
  timeoutMs?: number
}

export function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    params.append(key, String(value))
  }
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

function extractErrorMessage(status: number, body: unknown): string {
  if (typeof body === 'string' && body.trim()) return body.trim()
  if (body && typeof body === 'object') {
    const record = body as ApiErrorPayload
    const candidate = record.message ?? record.detail ?? record.msg ?? record.error
    if (typeof candidate === 'string' && candidate.trim()) return candidate.trim()
  }
  if (status === 401) return '登录已过期，请重新登录'
  if (status === 403) return '没有权限访问该资源'
  if (status === 404) return '接口不存在或资源已删除'
  if (status === 502 || status === 503) return '上游服务不可用，请稍后重试'
  return `请求失败（HTTP ${status}）`
}

function combineSignals(timeoutMs: number, external?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(timeoutMs)
  if (!external) return timeout
  // Chrome 116+ / Node 20+ 才有 AbortSignal.any，退化时只用外部信号
  const anyFn = (AbortSignal as unknown as { any?: (signals: AbortSignal[]) => AbortSignal }).any
  return typeof anyFn === 'function' ? anyFn([timeout, external]) : external
}

export async function request<T>(
  method: HttpMethod,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  if (USE_MOCK) {
    const { mockRequest } = await import('../mock')
    return mockRequest<T>(method, path, { query: options.query, body: options.body })
  }

  const url = `${API_BASE}${path}${buildQuery(options.query)}`
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  let payload: string | undefined
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(url, {
      method,
      headers,
      body: payload,
      signal: combineSignals(options.timeoutMs ?? 30_000, options.signal),
      credentials: 'same-origin',
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError(-1, '请求已取消')
    }
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new ApiError(0, `请求超时：服务在 ${Math.ceil((options.timeoutMs ?? 30_000) / 1000)} 秒内未响应`)
    }
    throw new ApiError(0, '网络异常：无法连接后端服务')
  }

  if (response.status === 401) {
    setToken(null)
    unauthorizedHandler?.()
    throw new ApiError(401, '登录已过期，请重新登录', null)
  }

  const text = await response.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = text
    }
  }

  if (!response.ok) {
    throw new ApiError(response.status, extractErrorMessage(response.status, body), body)
  }

  return (body ?? ({} as T)) as T
}

/** 便捷方法：多数调用点只用这几个 */
export const http = {
  get: <T>(path: string, options?: Omit<RequestOptions, 'body'>) => request<T>('GET', path, options),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>('POST', path, { ...options, body }),
  put: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>('PUT', path, { ...options, body }),
  del: <T>(path: string, options?: RequestOptions) => request<T>('DELETE', path, options),
}

/** 供配置页处理任意嵌套值的窄化用；不参与运行时逻辑 */
export type AnyConfigValue = ConfigValue
