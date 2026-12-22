/**
 * SSE 封装（原生 EventSource）。
 *
 * 设计要点：
 * - 统一返回 `close()`，页面/store 卸载必须调用，避免后端连接泄漏；
 * - 命名事件（source / done / error）与 EventSource 自身的传输错误要分开：
 *   传输错误会再抛一次 `error`，这里用 `ev instanceof MessageEvent && ev.data` 区分；
 * - `VITE_USE_MOCK=1` 时走 mock 的事件回放（同样的 3 个事件名），页面代码零差异；
 * - EventSource 不能自定义请求头，认证 token 通过 `?token=` 传递（后端两种都支持时优先它）。
 */
import { API_BASE, USE_MOCK, getToken } from './client'
import type { JobDoneEvent, JobErrorEvent, JobSourceEvent, LogEntry } from './types'

export interface Subscription {
  close(): void
}

export interface JobEventHandlers {
  onSource?: (event: JobSourceEvent) => void
  onDone?: (event: JobDoneEvent) => void
  onErrorEvent?: (event: JobErrorEvent) => void
  /** 连接建立（可用于停止轮询兜底） */
  onOpen?: () => void
  /** 传输层失败/连接被关闭；调用方应改用轮询兜底 */
  onTransportError?: (reason: string) => void
}

export interface LogEventHandlers {
  onLog?: (entry: LogEntry) => void
  onOpen?: () => void
  onTransportError?: (reason: string) => void
}

export interface StreamTarget {
  path: string
  query?: Record<string, string | number | undefined>
}

function buildStreamUrl({ path, query }: StreamTarget): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === '') continue
    params.append(key, String(value))
  }
  const token = getToken()
  if (token) params.append('token', token)
  const qs = params.toString()
  return `${API_BASE}${path}${qs ? `?${qs}` : ''}`
}

function isNamedMessage(event: Event): event is MessageEvent<string> {
  return event instanceof MessageEvent && typeof event.data === 'string' && event.data.length > 0
}

/**
 * 通用 SSE 订阅。事件名 → handler 映射，未列出的事件被忽略。
 * 返回可取消订阅；对同一个 EventSource 多次 close 是安全的。
 */
export function openEventStream<THandlers extends Record<string, (payload: unknown) => void>>(
  target: StreamTarget,
  handlers: THandlers,
  hooks: { onOpen?: () => void; onTransportError?: (reason: string) => void } = {},
): Subscription {
  const url = buildStreamUrl(target)
  let source: EventSource
  try {
    source = new EventSource(url)
  } catch {
    hooks.onTransportError?.('EventSource 不可用')
    return { close: () => undefined }
  }

  let closed = false

  source.onopen = () => {
    if (!closed) hooks.onOpen?.()
  }

  for (const name of Object.keys(handlers)) {
    source.addEventListener(name, (event: Event) => {
      if (closed) return
      if (!isNamedMessage(event)) return
      let payload: unknown
      try {
        payload = JSON.parse(event.data)
      } catch {
        return
      }
      handlers[name]?.(payload)
    })
  }

  // 命名事件 `error` 与传输错误共用事件名：MessageEvent 才有 data
  source.addEventListener('error', (event: Event) => {
    if (closed) return
    if (isNamedMessage(event)) return
    // readyState=2 表示连接被永久关闭，交给调用方兜底
    if (source.readyState === EventSource.CLOSED) {
      hooks.onTransportError?.('SSE 连接已关闭')
    } else {
      hooks.onTransportError?.('SSE 连接中断，正在重连')
    }
  })

  return {
    close() {
      if (closed) return
      closed = true
      source.close()
    },
  }
}

/** 作业进度流：`GET /api/jobs/{id}/events` */
export function subscribeJobEvents(jobId: string, handlers: JobEventHandlers): Subscription {
  if (USE_MOCK) {
    let closed = false
    let cancel: (() => void) | null = null
    // 动态 import：mock 只在 VITE_USE_MOCK=1 时被加载
    void import('../mock').then((mod) => {
      if (closed) return
      cancel = mod.mockSubscribeJobEvents(jobId, {
        onSource: handlers.onSource,
        onDone: handlers.onDone,
        onError: handlers.onErrorEvent,
        onOpen: handlers.onOpen,
      })
    })
    return {
      close() {
        closed = true
        cancel?.()
        cancel = null
      },
    }
  }

  return openEventStream(
    { path: `/api/jobs/${encodeURIComponent(jobId)}/events` },
    {
      source: (payload) => handlers.onSource?.(payload as JobSourceEvent),
      done: (payload) => handlers.onDone?.(payload as JobDoneEvent),
      error: (payload) => handlers.onErrorEvent?.(payload as JobErrorEvent),
    },
    {
      onOpen: handlers.onOpen,
      onTransportError: handlers.onTransportError,
    },
  )
}

/** 日志流：`GET /api/logs/stream`，data 为单条 JSON 或 JSON 数组 */
export function subscribeLogStream(handlers: LogEventHandlers): Subscription {
  if (USE_MOCK) {
    let closed = false
    let timer: ReturnType<typeof setInterval> | null = null
    void import('../mock').then((mod) => {
      if (closed) return
      let tick = 0
      handlers.onOpen?.()
      timer = setInterval(() => {
        tick += 1
        handlers.onLog?.(mod.mockLogLine(tick))
      }, 4000)
    })
    return {
      close() {
        closed = true
        if (timer) clearInterval(timer)
        timer = null
      },
    }
  }

  const handle = (payload: unknown) => {
    const list = Array.isArray(payload) ? payload : [payload]
    for (const item of list) {
      if (item && typeof item === 'object') {
        const entry = item as Partial<LogEntry>
        if (typeof entry.msg === 'string') {
          handlers.onLog?.({
            ts: entry.ts ?? new Date().toISOString(),
            level: entry.level ?? 'info',
            msg: entry.msg,
          })
          continue
        }
      }
      handlers.onLog?.({
        ts: new Date().toISOString(),
        level: 'info',
        msg: typeof item === 'string' ? item : JSON.stringify(item),
      })
    }
  }

  return openEventStream(
    { path: '/api/logs/stream' },
    { message: handle, log: handle, data: handle },
    { onOpen: handlers.onOpen, onTransportError: handlers.onTransportError },
  )
}

/** 供 mock 复用：把 SSE 原始 text 解析成事件（单测/调试用） */
export function parseSseChunk(chunk: string): { event: string; data: string }[] {
  return chunk
    .split('\n\n')
    .map((block) => {
      let event = 'message'
      const data: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).trim())
      }
      return { event, data: data.join('\n') }
    })
    .filter((item) => item.data.length > 0)
}
