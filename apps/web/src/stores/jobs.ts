import { computed, reactive, ref } from 'vue'

import { defineStore } from 'pinia'

import { ApiError, queryApi } from '@/api'
import { subscribeJobEvents, type Subscription } from '@/api/sse'
import type {
  Job,
  JobState,
  LicenseRecordWithRaw,
  PerSourceStatus,
  QueryAccepted,
  QueryRequest,
  TargetKind,
} from '@/api/types'

export type StreamStatus = 'idle' | 'connecting' | 'open' | 'polling' | 'closed' | 'failed'

/** 实时作业：SSE 推进的本地视图，切页不丢 */
export interface LiveJob {
  id: string
  target: { value: string; kind: string }
  mode: string
  sources: string[]
  state: JobState
  createdAt: string
  finishedAt: string | null
  perSource: Record<string, PerSourceStatus>
  recordsReady: boolean
  records: LicenseRecordWithRaw[]
  resolvedKind: string | null
  normalized: string | null
  /** 后端给出的主体 key（entity_key），用于跳主体详情 */
  entityKey: string | null
  stream: StreamStatus
  streamError: string | null
}

/** 重试只需要目标与每源状态，作业详情抽屉里可以直接构造 */
export interface RetryableJob {
  target: { value: string; kind: string }
  per_source: Record<string, PerSourceStatus>
}

const LAST_JOB_KEY = 'qq.lastJob'
const TERMINAL: JobState[] = ['done', 'partial', 'failed']

function readLastJob(): string | null {
  try {
    return localStorage.getItem(LAST_JOB_KEY)
  } catch {
    return null
  }
}

function stateRank(state: string): number {
  switch (state) {
    case 'running':
      return 1
    case 'ok':
    case 'cached':
    case 'failed':
    case 'skipped':
      return 2
    default:
      return 0
  }
}

function isTerminal(state: JobState): boolean {
  return TERMINAL.includes(state)
}

/**
 * 作业 store。
 *
 * SSE 连接放在 store 而不是页面：QueryPage / JobsPage 切来切去时，
 * 作业进度与结果继续在后台回填，回来就是最新状态。
 */
export const useJobsStore = defineStore('jobs', () => {
  const live = reactive<Record<string, LiveJob>>({})
  const lastJobId = ref<string | null>(readLastJob())

  const submitting = ref(false)
  const submitError = ref<string | null>(null)

  const jobList = ref<Job[]>([])
  const total = ref(0)
  const listLoading = ref(false)
  const listError = ref<string | null>(null)
  const listQuery = reactive<{ limit: number; offset: number; state: JobState | '' }>({
    limit: 20,
    offset: 0,
    state: '',
  })

  const subscriptions = new Map<string, Subscription>()
  const pollers = new Map<string, ReturnType<typeof setInterval>>()

  const lastLive = computed<LiveJob | null>(() => (lastJobId.value ? (live[lastJobId.value] ?? null) : null))
  const runningCount = computed(() => Object.values(live).filter((entry) => !isTerminal(entry.state)).length)

  function liveJob(id: string | null | undefined): LiveJob | null {
    if (!id) return null
    return live[id] ?? null
  }

  function rememberLast(id: string | null): void {
    lastJobId.value = id
    try {
      if (id) localStorage.setItem(LAST_JOB_KEY, id)
      else localStorage.removeItem(LAST_JOB_KEY)
    } catch {
      /* ignore */
    }
  }

  function createLiveEntry(accepted: QueryAccepted, request: QueryRequest): LiveJob {
    const perSource: Record<string, PerSourceStatus> = {}
    for (const sourceId of accepted.planned_sources) {
      perSource[sourceId] = { state: 'queued', attempt: 0, ms: 0, records: 0, error: null }
    }
    const entry: LiveJob = {
      id: accepted.job_id,
      target: { value: request.target.value, kind: request.target.kind ?? accepted.resolved_target.kind },
      mode: request.mode,
      sources: [...accepted.planned_sources],
      state: 'queued',
      createdAt: new Date().toISOString(),
      finishedAt: null,
      perSource,
      recordsReady: false,
      records: [],
      resolvedKind: accepted.resolved_target.kind,
      normalized: accepted.resolved_target.normalized,
      entityKey: null,
      stream: 'connecting',
      streamError: null,
    }
    live[entry.id] = entry
    return entry
  }

  /** 把服务端 Job 合并进 live 视图；不允许 SSE 已推进的状态被迟到的 GET 回退 */
  function mergeJob(job: Job, summary = false): void {
    const existing = live[job.id]
    const perSource: Record<string, PerSourceStatus> = { ...(existing?.perSource ?? {}) }
    for (const [sourceId, status] of Object.entries(job.per_source ?? {})) {
      const previous = perSource[sourceId]
      if (previous && stateRank(previous.state) > stateRank(status.state)) {
        perSource[sourceId] = { ...previous }
      } else {
        perSource[sourceId] = { ...status }
      }
    }

    const state =
      existing && isTerminal(existing.state) && !isTerminal(job.state) ? existing.state : job.state

    live[job.id] = {
      id: job.id,
      target: job.target,
      mode: job.mode,
      sources: job.sources,
      state,
      createdAt: job.created_at,
      finishedAt: job.finished_at ?? existing?.finishedAt ?? null,
      perSource,
      // /jobs 列表 intentionally omits payload rows; never erase records
      // already loaded via /jobs/{id} or SSE when that compact response arrives.
      recordsReady: Boolean(existing?.recordsReady || (!summary && isTerminal(job.state) && Array.isArray(job.records))),
      records: !summary && isTerminal(job.state) ? (job.records ?? []) : (existing?.records ?? []),
      resolvedKind: existing?.resolvedKind ?? job.target.kind,
      normalized: job.target.normalized ?? existing?.normalized ?? job.target.value,
      entityKey: job.target.entity_key ?? existing?.entityKey ?? null,
      stream: existing?.stream ?? 'idle',
      streamError: existing?.streamError ?? null,
    }
  }

  async function loadJob(id: string): Promise<Job | null> {
    try {
      const job = await queryApi.getJob(id)
      mergeJob(job)
      if (isTerminal(job.state)) live[id].streamError = null
      return job
    } catch (error) {
      const entry = live[id]
      if (entry) {
        entry.streamError = error instanceof ApiError ? error.message : '读取作业失败'
      }
      if (error instanceof ApiError && error.code === 404) {
        stopStream(id)
      }
      return null
    }
  }

  function stopPolling(id: string): void {
    const timer = pollers.get(id)
    if (timer) {
      clearInterval(timer)
      pollers.delete(id)
    }
  }

  /** SSE 不可用时的兜底：每 2.5s 拉一次作业状态，直到终态 */
  function startPolling(id: string): void {
    if (pollers.has(id)) return
    const timer = setInterval(() => {
      const entry = live[id]
      if (!entry) {
        stopPolling(id)
        return
      }
      void loadJob(id).then((job) => {
        if (job && isTerminal(job.state)) {
          const current = live[id]
          if (current) current.stream = 'closed'
          stopPolling(id)
        }
      })
    }, 2500)
    pollers.set(id, timer)
  }

  function stopStream(id: string): void {
    const subscription = subscriptions.get(id)
    if (subscription) {
      subscription.close()
      subscriptions.delete(id)
    }
    stopPolling(id)
    const entry = live[id]
    if (entry && entry.stream !== 'failed') entry.stream = 'closed'
  }

  function ensureStream(id: string, force = false): void {
    const entry = live[id]
    if (!entry) return
    if (subscriptions.has(id)) {
      if (!force) return
      stopStream(id)
    }
    if (entry.stream === 'closed' || entry.stream === 'failed') return

    entry.stream = 'connecting'
    const subscription = subscribeJobEvents(id, {
      onOpen: () => {
        const current = live[id]
        if (!current) return
        current.stream = 'open'
        current.streamError = null
        stopPolling(id)
      },
      onSource: (event) => {
        const current = live[id]
        if (!current) return
        const previous = current.perSource[event.source_id]
        if (previous && stateRank(previous.state) > stateRank(event.state)) return
        current.perSource[event.source_id] = {
          ...event,
          state: event.state,
          attempt: event.attempt ?? previous?.attempt ?? 1,
          ms: event.ms ?? previous?.ms ?? 0,
          records: event.records ?? previous?.records ?? 0,
          error: event.error ?? null,
        }
        if (current.state === 'queued') current.state = 'running'
      },
      onDone: (event) => {
        const current = live[id]
        if (!current) return
        current.state = event.state
        current.finishedAt = new Date().toISOString()
        stopStream(id)
        current.stream = 'closed'
        // done 事件不带完整 records，补一次 GET 拿到结果集
        void loadJob(id)
      },
      onErrorEvent: (event) => {
        const current = live[id]
        if (!current) return
        current.streamError = event.message
        if (event.kind === 'not_found') current.stream = 'failed'
      },
      onTransportError: (reason) => {
        const current = live[id]
        if (!current || current.stream === 'closed' || current.stream === 'failed') return
        current.stream = 'polling'
        current.streamError = reason
        startPolling(id)
      },
    })
    subscriptions.set(id, subscription)
  }

  async function createJob(request: QueryRequest): Promise<LiveJob> {
    submitting.value = true
    submitError.value = null
    try {
      const accepted = await queryApi.create(request)
      const entry = createLiveEntry(accepted, request)
      rememberLast(entry.id)
      ensureStream(entry.id)
      return entry
    } catch (error) {
      submitError.value = error instanceof ApiError ? error.message : '发起查询失败'
      throw error
    } finally {
      submitting.value = false
    }
  }

  /**
   * 重试失败源：契约里没有单独的 retry 端点，等价做法是用原目标 +
   * 失败源列表 + force_refresh 再发一次 /api/query，产生一个新作业。
   */
  function toRetryable(job: Job | LiveJob | RetryableJob): RetryableJob {
    if ('per_source' in job) return { target: job.target, per_source: job.per_source }
    return { target: job.target, per_source: job.perSource }
  }

  async function retrySources(job: Job | LiveJob | RetryableJob, sourceIds: string[]): Promise<LiveJob> {
    const normalized = toRetryable(job)
    const request: QueryRequest = {
      target: { value: normalized.target.value, kind: normalized.target.kind as TargetKind | undefined },
      sources: [...sourceIds],
      mode: 'force_refresh',
    }
    return createJob(request)
  }

  /**
   * 断点重试：走后端 `POST /api/jobs/{id}/retry`，只打失败的源。
   *
   * 与 retrySources 的分工：
   * - 这里用于「作业详情里的重试失败源」——由后端根据原作业的 per_source 决定重试谁，
   *   前端不重建 QueryRequest，避免两边对「哪些源失败了」的判断漂移；
   * - retrySources 用于页面上针对某个具体源的「重试该源」。
   */
  async function retryFailed(jobId: string): Promise<{ jobId: string; retried: string[] }> {
    const response = await queryApi.retryJob(jobId)
    const nextId = response.job_id || jobId
    const retried = response.retried ?? []
    if (nextId !== jobId) {
      const job = await loadJob(nextId)
      const entry = live[nextId]
      if (entry && !isTerminal(entry.state)) ensureStream(nextId)
      if (job) rememberLast(nextId)
    } else {
      await loadJob(jobId)
    }
    return { jobId: nextId, retried }
  }

  function failedSources(job: Job | LiveJob | RetryableJob): string[] {
    return Object.entries(toRetryable(job).per_source)
      .filter(([, status]) => status.state === 'failed')
      .map(([sourceId]) => sourceId)
  }

  let listRequest = 0
  async function fetchList(patch?: Partial<{ limit: number; offset: number; state: JobState | '' }>): Promise<void> {
    const request = ++listRequest
    if (patch) Object.assign(listQuery, patch)
    listLoading.value = true
    listError.value = null
    try {
      const response = await queryApi.listJobs({
        limit: listQuery.limit,
        offset: listQuery.offset,
        state: listQuery.state,
      })
      if (request !== listRequest) return
      jobList.value = response.items ?? []
      total.value = response.total ?? 0
      // 只刷新已经在跟踪的作业，避免列表翻页把 live 撑大
      for (const job of jobList.value) if (live[job.id]) mergeJob(job, true)
    } catch (error) {
      if (request !== listRequest) return
      listError.value = error instanceof ApiError ? error.message : '读取作业列表失败'
    } finally {
      if (request === listRequest) listLoading.value = false
    }
  }

  /** 打开作业详情：先拉一次最新状态，未完成则挂上 SSE */
  async function openJob(id: string): Promise<Job | null> {
    const job = await loadJob(id)
    const entry = live[id]
    if (entry && !isTerminal(entry.state)) ensureStream(id)
    return job
  }

  /**
   * 把「不是本端创建的作业」挂到 live 视图上（批量提交返回的 job_id 就是这种）。
   * 与 openJob 的差别：返回 live 条目并记住为最近作业，页面可以直接接管进度。
   */
  async function attachJob(id: string): Promise<LiveJob | null> {
    await loadJob(id)
    const entry = live[id] ?? null
    if (!entry) return null
    rememberLast(id)
    if (!isTerminal(entry.state)) ensureStream(id)
    return entry
  }

  /** 刷新页面后恢复上一次作业（结果不会白屏） */
  async function restoreLast(): Promise<LiveJob | null> {
    const id = lastJobId.value
    if (!id) return null
    const existing = live[id]
    if (existing) {
      if (!isTerminal(existing.state)) ensureStream(id)
      return existing
    }
    try {
      const job = await queryApi.getJob(id)
      mergeJob(job)
      if (!isTerminal(job.state)) ensureStream(id)
      return live[id] ?? null
    } catch (error) {
      if (error instanceof ApiError && error.code === 404) rememberLast(null)
      return null
    }
  }

  function stopAll(): void {
    for (const id of [...subscriptions.keys()]) stopStream(id)
    for (const id of [...pollers.keys()]) stopPolling(id)
  }

  /** 登出时用：清掉连接与本地记忆，避免下一个用户看到上一个人的结果 */
  function reset(): void {
    stopAll()
    ++listRequest
    listLoading.value = false
    rememberLast(null)
    for (const key of Object.keys(live)) delete live[key]
    jobList.value = []
    total.value = 0
    listError.value = null
    submitError.value = null
  }

  return {
    live,
    lastJobId,
    lastLive,
    runningCount,
    submitting,
    submitError,
    jobList,
    total,
    listLoading,
    listError,
    listQuery,
    liveJob,
    createJob,
    retrySources,
    retryFailed,
    failedSources,
    loadJob,
    openJob,
    attachJob,
    restoreLast,
    fetchList,
    ensureStream,
    stopStream,
    stopAll,
    reset,
  }
})
