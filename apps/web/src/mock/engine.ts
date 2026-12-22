/**
 * Mock 作业引擎：模拟「一个源成功 + 一个源失败」的完整事件流。
 *
 * 作业在 POST /api/query 时就开始跑（和真后端一致），SSE 订阅只是挂载监听，
 * 因此切页/重连都能补回当前进度，QueryPage 的 store 逻辑与真接口完全同构。
 */
import type {
  IcpType,
  Job,
  JobDoneEvent,
  JobListQuery,
  JobListResponse,
  JobSourceEvent,
  JobState,
  PerSourceStatus,
  QueryAccepted,
  QueryRequest,
  SourceError,
} from '@/api/types'

import { detectTarget } from '@/utils/detect'

import {
  buildIcpRecords,
  MOCK_ALL_SOURCES,
  MOCK_FAILING_SOURCE,
  isoAgo,
} from './fixtures'

export interface JobStreamHandlers {
  onSource?: (event: JobSourceEvent) => void
  onDone?: (event: JobDoneEvent) => void
  onError?: (event: { job_id?: string; kind?: string; message: string }) => void
  onOpen?: () => void
}

interface MockJobEntry {
  job: Job
  timers: ReturnType<typeof setTimeout>[]
  subscribers: Set<JobStreamHandlers>
}

const entries = new Map<string, MockJobEntry>()
let jobSeq = 0

function nextJobId(): string {
  jobSeq += 1
  return `j_mock_${Date.now().toString(36)}_${jobSeq}`
}

function queuedStatus(): PerSourceStatus {
  return { state: 'queued', attempt: 0, ms: 0, records: 0, error: null }
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function emitSource(entry: MockJobEntry, sourceId: string): void {
  const status = entry.job.per_source[sourceId]
  if (!status) return
  const event: JobSourceEvent = {
    source_id: sourceId,
    state: status.state,
    attempt: status.attempt,
    ms: status.ms,
    records: status.records,
    cached: status.state === 'cached',
    error: status.error,
  }
  for (const handler of entry.subscribers) handler.onSource?.(event)
}

function emitDone(entry: MockJobEntry): void {
  const failed = entry.job.sources.filter((id) => entry.job.per_source[id]?.state === 'failed')
  const event: JobDoneEvent = {
    job_id: entry.job.id,
    state: entry.job.state,
    failed,
    reason: failed.length ? '部分源受限，已返回其余源的结果' : undefined,
  }
  for (const handler of entry.subscribers) handler.onDone?.(event)
}

function schedule(entry: MockJobEntry, delay: number, task: () => void): void {
  const timer = setTimeout(() => {
    // 作业可能已被清理（例如 store 主动释放），此时不再推进
    if (!entries.has(entry.job.id)) return
    task()
  }, delay)
  entry.timers.push(timer)
}

function setStatus(entry: MockJobEntry, sourceId: string, patch: Partial<PerSourceStatus>): void {
  const current = entry.job.per_source[sourceId] ?? queuedStatus()
  entry.job.per_source[sourceId] = { ...current, ...patch }
}

function startTimeline(entry: MockJobEntry): void {
  const { job } = entry
  const keyword = job.target.value
  let lastEnd = 0

  job.sources.forEach((sourceId, index) => {
    const startAt = 380 + index * 820
    const durationMs = sourceId === 'miit_icp' ? 2100 : sourceId === MOCK_FAILING_SOURCE ? 900 : 600
    const endAt = startAt + durationMs
    lastEnd = Math.max(lastEnd, endAt)

    schedule(entry, startAt, () => {
      setStatus(entry, sourceId, { state: 'running', attempt: 1 })
      emitSource(entry, sourceId)
    })

    schedule(entry, endAt, () => {
      if (sourceId === MOCK_FAILING_SOURCE) {
        // 关键词含 captcha 时演示「作业模式拿不到验证码」：作业里没法代填，只能引导去速查页
        const error: SourceError = /captcha/i.test(keyword)
          ? { kind: 'captcha_required', message: '需要输入验证码（服务端已保留会话）' }
          : { kind: 'blocked', message: '上游返回 403：当前出口 IP 被风控，需过码或换代理后重试' }
        setStatus(entry, sourceId, {
          state: 'failed',
          attempt: 1,
          ms: durationMs,
          records: 0,
          error,
        })
      } else if (sourceId === 'miit_icp') {
        const records = buildIcpRecords(keyword, job.target.kind)
        job.records = [...job.records, ...records]
        setStatus(entry, sourceId, {
          state: 'ok',
          attempt: 1,
          ms: durationMs,
          records: records.length,
          error: null,
        })
      } else {
        setStatus(entry, sourceId, {
          state: 'ok',
          attempt: 1,
          ms: durationMs,
          records: 0,
          error: null,
        })
      }
      emitSource(entry, sourceId)
    })
  })

  schedule(entry, lastEnd + 260, () => {
    const failed = job.sources.filter((id) => job.per_source[id]?.state === 'failed')
    job.state = failed.length > 0 ? 'partial' : 'done'
    job.finished_at = new Date().toISOString()
    entry.timers.forEach((timer) => clearTimeout(timer))
    entry.timers = []
    emitDone(entry)
  })
}

export function createJob(request: QueryRequest): QueryAccepted {
  const value = request.target?.value?.trim() ?? ''
  const detected = detectTarget(value)
  const kind = request.target?.kind ?? detected.kind
  const planned =
    request.sources === 'all'
      ? [...MOCK_ALL_SOURCES]
      : Array.isArray(request.sources) && request.sources.length > 0
        ? [...request.sources]
        : [...MOCK_ALL_SOURCES]

  const id = nextJobId()
  const perSource: Record<string, PerSourceStatus> = {}
  for (const sourceId of planned) perSource[sourceId] = queuedStatus()

  const job: Job = {
    id,
    target: { value, kind },
    sources: planned,
    mode: request.mode ?? 'cache_then_refresh',
    state: 'queued',
    created_at: new Date().toISOString(),
    finished_at: null,
    per_source: perSource,
    records: [],
  }

  const entry: MockJobEntry = { job, timers: [], subscribers: new Set() }
  entries.set(id, entry)
  startTimeline(entry)

  return {
    job_id: id,
    resolved_target: { kind, normalized: detected.normalized || value },
    planned_sources: planned,
  }
}

export function createBatchJob(type: IcpType, keywords: string[]): { job_id: string } {
  const keyword = keywords[0] ?? ''
  const accepted = createJob({
    target: { value: keyword },
    sources: 'all',
    mode: 'cache_then_refresh',
    options: { icp_type: type, pageSize: keywords.length },
  })
  // 批量作业的剩余关键词在 mock 里不展开：真实后端会为每个关键词建立目标
  return { job_id: accepted.job_id }
}

/**
 * 断点重试：与后端 `POST /api/jobs/{id}/retry` 同构 ——
 * 只重试失败的源，成功的源不再打一次，返回新作业 id。
 */
export function retryFailedSources(id: string): { ok: true; job_id: string; retried: string[] } | null {
  const entry = entries.get(id)
  if (!entry) return null
  const failed = Object.entries(entry.job.per_source)
    .filter(([, status]) => status.state === 'failed')
    .map(([sourceId]) => sourceId)
  if (failed.length === 0) return { ok: true, job_id: id, retried: [] }
  const accepted = createJob({
    target: { value: entry.job.target.value, kind: entry.job.target.kind as QueryRequest['target']['kind'] },
    sources: failed,
    mode: 'force_refresh',
  })
  return { ok: true, job_id: accepted.job_id, retried: failed }
}

export function getJob(id: string): Job | null {
  const entry = entries.get(id)
  return entry ? clone(entry.job) : null
}

export function listJobs(query: JobListQuery): JobListResponse {
  const all = [...entries.values()]
    .map((entry) => entry.job)
    .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
    .filter((job) => (query.state ? job.state === query.state : true))
  const offset = Math.max(0, query.offset ?? 0)
  const limit = Math.max(1, query.limit ?? 20)
  return {
    items: all.slice(offset, offset + limit).map((job) => clone(job)),
    total: all.length,
  }
}

/** 演示用：预置一条历史作业，进入 /jobs 就有内容可看 */
export function seedJob(): void {
  if (entries.size > 0) return
  const id = 'j_mock_seed'
  const perSource: Record<string, PerSourceStatus> = {
    miit_icp: { state: 'ok', attempt: 1, ms: 1840, records: 2, error: null },
    mps_beian: {
      state: 'failed',
      attempt: 2,
      ms: 1200,
      records: 0,
      error: { kind: 'captcha_failed', message: '点选文字验证码未通过（attempt 2）' },
    },
  }
  entries.set(id, {
    job: {
      id,
      target: { value: 'baidu.com', kind: 'domain' },
      sources: ['miit_icp', 'mps_beian'],
      mode: 'cache_then_refresh',
      state: 'partial',
      created_at: isoAgo(1000 * 60 * 42),
      finished_at: isoAgo(1000 * 60 * 41),
      per_source: perSource,
      records: buildIcpRecords('baidu.com', 'domain'),
    },
    timers: [],
    subscribers: new Set(),
  })
  const secondId = 'j_mock_seed_2'
  entries.set(secondId, {
    job: {
      id: secondId,
      target: { value: '北京云启科技有限公司', kind: 'entity_name' },
      sources: ['miit_icp'],
      mode: 'force_refresh',
      state: 'done',
      created_at: isoAgo(1000 * 60 * 60 * 5),
      finished_at: isoAgo(1000 * 60 * 60 * 5 - 6500),
      per_source: { miit_icp: { state: 'ok', attempt: 1, ms: 6500, records: 3, error: null } },
      records: buildIcpRecords('北京云启科技有限公司', 'entity_name'),
    },
    timers: [],
    subscribers: new Set(),
  })
}

export function subscribeJob(id: string, handlers: JobStreamHandlers): () => void {
  const entry = entries.get(id)
  if (!entry) {
    handlers.onError?.({ job_id: id, kind: 'not_found', message: '作业不存在或已被清理' })
    return () => undefined
  }

  handlers.onOpen?.()

  // 补历史进度：晚订阅/重连不应丢事件
  for (const sourceId of Object.keys(entry.job.per_source)) {
    const status = entry.job.per_source[sourceId]
    if (!status) continue
    if (status.state === 'queued') continue
    handlers.onSource?.({
      source_id: sourceId,
      state: status.state,
      attempt: status.attempt,
      ms: status.ms,
      records: status.records,
      error: status.error,
    })
  }

  const finished: JobState[] = ['done', 'partial', 'failed']
  if (finished.includes(entry.job.state)) {
    const failed = entry.job.sources.filter((sourceId) => entry.job.per_source[sourceId]?.state === 'failed')
    handlers.onDone?.({ job_id: entry.job.id, state: entry.job.state, failed, reason: undefined })
    return () => undefined
  }

  entry.subscribers.add(handlers)
  return () => {
    entry.subscribers.delete(handlers)
  }
}

/** 给 store 兜底轮询用：作业是否还在跑 */
export function isRunning(id: string): boolean {
  const entry = entries.get(id)
  if (!entry) return false
  return !['done', 'partial', 'failed'].includes(entry.job.state)
}
