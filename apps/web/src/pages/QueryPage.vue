<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import {
  NAlert,
  NButton,
  NCard,
  NInput,
  NSelect,
  NSwitch,
  NTab,
  NTabs,
  NTag,
  useMessage,
  type SelectOption,
} from 'naive-ui'

import {
  ArrowForwardOutline,
  CloudUploadOutline,
  DocumentTextOutline,
  LayersOutline,
  RefreshOutline,
  SearchOutline,
} from '@vicons/ionicons5'

import { ApiError, batchApi, icpApi } from '@/api'
import type { IcpType, LicenseRecordWithRaw, QueryMode, QueryRequest, TargetKind } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import EvidenceDrawer from '@/components/EvidenceDrawer.vue'
import ResultTable from '@/components/ResultTable.vue'
import SourceProgressCard from '@/components/SourceProgressCard.vue'
import { useInstitutionsStore } from '@/stores/institutions'
import { useJobsStore } from '@/stores/jobs'
import { useSourcesStore } from '@/stores/sources'
import { targetKindLabel, detectTarget } from '@/utils/detect'
import { incomplete, jobStateMeta } from '@/utils/errors'
import {
  ICP_TYPES,
  icpTypeLabel,
  icpTypeMeta,
  toIcpRows,
  upstreamRowToView,
  type IcpRowView,
} from '@/utils/icp'

/**
 * `/console` 工作台查询台 —— 重活模式。
 *
 * 与 `/quick` 的分工：这里用异步作业 + SSE，能批量、能多源、能看每源进度、
 * 能对失败源做断点重试。速查页解决的是「查一条」，这里解决的是「查一批 + 查清楚」。
 */
const router = useRouter()
const route = useRoute()
const message = useMessage()
const jobsStore = useJobsStore()
const sourcesStore = useSourcesStore()
const institutionsStore = useInstitutionsStore()

/** 单条 / 批量：批量 = 多个作业（POST /api/batch），不是一次多源聚合 */
const entryMode = ref<string>('single')

const keyword = ref('')
const selectedType = ref<string>('auto')
const mode = ref<string>('cache_then_refresh')
const sourcesSelection = ref<string[]>([])
const pageSize = ref(10)
const page = ref(1)

/** `/` 直接聚焦输入框：键盘流用户不该为了查一条先点一下 */
const keywordInput = ref<{ focus?: () => void } | null>(null)

function onGlobalKeydown(event: KeyboardEvent): void {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return
  const target = event.target as HTMLElement | null
  const tag = target?.tagName?.toLowerCase() ?? ''
  if (tag === 'input' || tag === 'textarea' || tag === 'select' || target?.isContentEditable) return
  if (event.key !== '/') return
  event.preventDefault()
  entryMode.value = 'single'
  keywordInput.value?.focus?.()
}

const batchText = ref('')
const importing = ref(false)
const batchSubmitting = ref(false)
const batchType = ref<IcpType>('web')
const batchResult = ref<{ id: string; count: number } | null>(null)
const submittedType = ref<IcpType | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const retryingAll = ref(false)
const prefilled = ref<string | null>(null)

/** 批量上限与后端 BatchRequest 的 200 一致 */
const BATCH_LIMIT = 200

const activeJobId = ref<string | null>(null)
const retryingSource = ref<string | null>(null)

const upstreamMode = ref(false)
const upstreamLoading = ref(false)
const upstreamRows = ref<IcpRowView[]>([])
const upstreamPage = ref(1)
const upstreamPageSize = ref(10)
const upstreamTotal = ref(0)
const upstreamError = ref<string | null>(null)

const evidenceShow = ref(false)
const activeRecord = ref<LicenseRecordWithRaw | null>(null)

const activeJob = computed(() => jobsStore.liveJob(activeJobId.value))
const detected = computed(() => detectTarget(keyword.value))
const isFinished = computed(() =>
  activeJob.value ? ['done', 'partial', 'failed'].includes(activeJob.value.state) : false,
)
const uncertain = computed(() => {
  const job = activeJob.value
  return job && (job.state === 'failed' || job.state === 'partial' || !job.sources.length ||
    job.sources.some((id) => {
      const status = job.perSource[id]
      return !status || !['ok', 'cached'].includes(status.state) || incomplete(status)
    }))
})
const failedCount = computed(
  () => Object.values(activeJob.value?.perSource ?? {}).filter((status) => status.state === 'failed').length,
)
const failedSourceIds = computed(() =>
  Object.entries(activeJob.value?.perSource ?? {})
    .filter(([, status]) => status.state === 'failed')
    .map(([sourceId]) => sourceId),
)

/**
 * 作业模式没法代填人工验证码：把「哪个源要验证码」翻译成「去速查页的哪个机构/口径」。
 * 映射靠机构目录里的 source_id —— 拿不到就只给一条去机构速查页的通用链接。
 */
const captchaTargets = computed(() => {
  const out: { sourceId: string; label: string; institutionId: string | null; channelId: string | null }[] = []
  for (const [sourceId, status] of Object.entries(activeJob.value?.perSource ?? {})) {
    if (status.error?.kind !== 'captcha_required') continue
    let institutionId: string | null = null
    let channelId: string | null = null
    for (const institution of institutionsStore.items) {
      const channel = institution.channels.find((item) => item.source_id === sourceId && item.available)
      if (channel) {
        institutionId = institution.id
        channelId = channel.id
        break
      }
    }
    out.push({ sourceId, label: sourcesStore.label(sourceId), institutionId, channelId })
  }
  return out
})

function goCaptcha(target: { institutionId: string | null; channelId: string | null }): void {
  const keyword = activeJob.value?.target.value ?? ''
  if (target.institutionId) {
    void router.push({
      name: 'quick-institution',
      params: { institutionId: target.institutionId },
      query: { value: keyword, ...(target.channelId ? { channel: target.channelId } : {}) },
    })
    return
  }
  void router.push({ name: 'quick', ...(keyword ? { query: { value: keyword } } : {}) })
}

/* ------------------------------------------------------------------ */
/* 选项                                                                */
/* ------------------------------------------------------------------ */

const typeOptions: SelectOption[] = [
  {
    type: 'group',
    key: 'auto',
    label: '自动',
    children: [{ label: '自动识别（域名 / 企业名 / 信用代码 / 备案号）', value: 'auto' }],
  },
  {
    type: 'group',
    key: 'normal',
    label: '备案查询',
    children: ICP_TYPES.filter((item) => !item.illegal).map((item) => ({ label: item.label, value: item.value })),
  },
  {
    type: 'group',
    key: 'illegal',
    label: '违法违规核查',
    children: ICP_TYPES.filter((item) => item.illegal).map((item) => ({ label: item.label, value: item.value })),
  },
]

/** 批量提交必须给定明确类型：BatchRequest.type 不接受 auto */
const batchTypeOptions: SelectOption[] = [
  {
    type: 'group',
    key: 'normal',
    label: '备案查询',
    children: ICP_TYPES.filter((item) => !item.illegal).map((item) => ({ label: item.label, value: item.value })),
  },
  {
    type: 'group',
    key: 'illegal',
    label: '违法违规核查',
    children: ICP_TYPES.filter((item) => item.illegal).map((item) => ({ label: item.label, value: item.value })),
  },
]

const modeOptions: SelectOption[] = [
  { label: '缓存优先 + 回源刷新', value: 'cache_then_refresh' },
  { label: '仅用缓存', value: 'cache_only' },
  { label: '强制回源', value: 'force_refresh' },
]

const pageSizeOptions: SelectOption[] = [10, 20, 50, 100].map((size) => ({ label: `${size} 条`, value: size }))

const sourceOptions = computed<SelectOption[]>(() =>
  sourcesStore.items.map((source) => ({ label: source.label, value: source.id })),
)
const sourceSelectionSummary = computed(() =>
  sourcesSelection.value.length
    ? `指定 ${sourcesSelection.value.length} 个源`
    : `全部可用源${sourcesStore.items.length ? `（${sourcesStore.items.length}）` : ''}`,
)

const placeholder = computed(() => {
  if (selectedType.value === 'auto') return '输入域名、企业名称、统一社会信用代码或备案号，回车即可查询'
  const meta = icpTypeMeta(selectedType.value)
  return meta ? `查询${meta.label}：${meta.placeholder}` : '输入关键词'
})

/* ------------------------------------------------------------------ */
/* 关键词解析 / 导入 / 导出                                             */
/* ------------------------------------------------------------------ */

/**
 * 一行一个关键词；`.csv` 取第一列；去空、去重、跳过表头，最多 200 条。
 * 不引库：这就是 FileReader + 字符串切分能解决的事。
 */
function parseKeywordList(text: string): string[] {
  const rows = text.replace(/^\uFEFF/, '').split(/\r?\n/)
  const out: string[] = []
  const seen = new Set<string>()
  let first = true
  for (const raw of rows) {
    const line = raw.trim()
    if (!line) continue
    const cut = line.includes(',') ? (line.split(',')[0] ?? '') : line
    const value = cut.replace(/^"+|"+$/g, '').trim()
    if (!value) continue
    if (first) {
      first = false
      if (/^(关键词|关键字|keyword|keywords|domain|域名|value)$/i.test(value)) continue
    }
    if (seen.has(value)) continue
    seen.add(value)
    out.push(value)
    if (out.length > BATCH_LIMIT) break
  }
  return out
}

const batchKeywords = computed(() => parseKeywordList(batchText.value))

function readTextFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(reader.error ?? new Error('读取失败'))
    reader.readAsText(file, 'utf-8')
  })
}

function pickFile(): void {
  fileInput.value?.click()
}

async function onFilePicked(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  // 置空以便同一个文件能再选一次
  input.value = ''
  if (!file) return
  if (file.size > 4 * 1024 * 1024) {
    message.warning('文件超过 4MB，请先切分后再导入')
    return
  }
  importing.value = true
  try {
    const text = await readTextFile(file)
    const parsed = parseKeywordList(text)
    if (parsed.length === 0) {
      message.warning('文件里没有解析出关键词（一行一个，或 CSV 第一列）')
      return
    }
    if (parsed.length > BATCH_LIMIT) {
      message.warning('文件超过 200 个不同关键词，请分批导入。本次未替换输入内容。')
      return
    }
    batchText.value = parsed.join('\n')
    message.success(`已导入 ${parsed.length} 个关键词`)
  } catch {
    message.error('读取文件失败，请确认是 UTF-8 的 .txt / .csv')
  } finally {
    importing.value = false
  }
}

/* 导出/复制已经收到 ResultTable 内部（工具条 + 行尾按钮），页面不再自己拼 CSV */

/* ------------------------------------------------------------------ */
/* 提交                                                                */
/* ------------------------------------------------------------------ */

function resolveKind(): TargetKind {
  switch (selectedType.value) {
    case 'web':
    case 'bweb':
      return 'domain'
    case 'app':
    case 'bapp':
    case 'mapp':
    case 'bmapp':
    case 'kapp':
    case 'bkapp':
      return 'app_name'
    default:
      return detected.value.kind
  }
}

async function submit(): Promise<void> {
  const value = keyword.value.trim()
  if (!value) {
    message.warning('请先输入要查询的关键词')
    return
  }
  if (jobsStore.submitting) return

  const request: QueryRequest = {
    target: { value, kind: resolveKind() },
    sources: sourcesSelection.value.length ? [...sourcesSelection.value] : 'all',
    mode: mode.value as QueryMode,
    options: {
      pageNum: 1,
      pageSize: pageSize.value,
      ...(selectedType.value !== 'auto' ? { icp_type: selectedType.value as IcpType } : {}),
    },
  }

  try {
    const live = await jobsStore.createJob(request)
    submittedType.value = request.options?.icp_type ?? null
    activeJobId.value = live.id
    page.value = 1
    upstreamMode.value = false
    upstreamRows.value = []
    upstreamError.value = null
  } catch (cause) {
    message.error(cause instanceof ApiError ? cause.message : '发起查询失败')
  }
}

async function submitBatch(): Promise<void> {
  const keywords = batchKeywords.value
  if (keywords.length === 0) {
    message.warning('请先粘贴关键词（一行一个），或用「导入」读取 .txt / .csv')
    return
  }
  if (keywords.length > BATCH_LIMIT || batchSubmitting.value || importing.value) return
  batchSubmitting.value = true
  const type = batchType.value
  try {
    const accepted = await batchApi.create({
      type,
      keywords,
      pageNum: 1,
      pageSize: pageSize.value,
    })
    if (!accepted.job_id || accepted.count === 0) {
      message.warning('未收到有效的作业编号，请检查任务队列后再试。')
      return
    }
    const total = accepted.count ?? keywords.length
    message.success(`已提交 ${total} 个作业，正在打开第一个作业的进度`)
    const entry = await jobsStore.attachJob(accepted.job_id)
    if (entry) {
      submittedType.value = type
      batchResult.value = { id: entry.id, count: total }
      activeJobId.value = entry.id
      page.value = 1
      upstreamMode.value = false
    } else {
      message.warning('作业已创建，但读取进度失败，可到任务队列查看')
      void router.push({ name: 'jobs' })
    }
  } catch (cause) {
    message.error(cause instanceof ApiError ? cause.message : '批量提交失败')
  } finally {
    batchSubmitting.value = false
  }
}

async function handleRetrySource(sourceId: string): Promise<void> {
  const job = activeJob.value
  if (!job) return
  retryingSource.value = sourceId
  try {
    const created = await jobsStore.retrySources({ target: job.target, per_source: job.perSource }, [sourceId])
    message.success(`已重新发起 ${sourcesStore.label(sourceId)} 的查询`)
    activeJobId.value = created.id
    page.value = 1
  } catch (cause) {
    message.error(cause instanceof ApiError ? cause.message : '重试失败')
  } finally {
    retryingSource.value = null
  }
}

/** 断点重试：交给后端 POST /api/jobs/{id}/retry，只打失败的源 */
async function handleRetryAllFailed(): Promise<void> {
  const job = activeJob.value
  if (!job || failedSourceIds.value.length === 0) return
  retryingAll.value = true
  try {
    const result = await jobsStore.retryFailed(job.id)
    if (result.retried.length === 0) {
      message.info('后端判定该作业没有需要重试的失败源')
      return
    }
    message.success(`已重试 ${result.retried.length} 个失败源，新作业已接管进度`)
    activeJobId.value = result.jobId
    page.value = 1
    upstreamMode.value = false
  } catch (cause) {
    message.error(cause instanceof ApiError ? cause.message : '重试失败')
  } finally {
    retryingAll.value = false
  }
}

async function refreshActive(): Promise<void> {
  if (!activeJobId.value) return
  await jobsStore.loadJob(activeJobId.value)
  if (activeJob.value && !isFinished.value) jobsStore.ensureStream(activeJobId.value)
}

/* ------------------------------------------------------------------ */
/* 结果表                                                              */
/* ------------------------------------------------------------------ */

let upstreamRequest = 0
watch(activeJobId, () => {
  ++upstreamRequest
  upstreamMode.value = false
  upstreamRows.value = []
  upstreamError.value = null
  upstreamLoading.value = false
})

const clientRows = computed(() => toIcpRows(activeJob.value?.records ?? []))

const tableRows = computed(() => (upstreamMode.value ? upstreamRows.value : clientRows.value))
const tablePage = computed(() => (upstreamMode.value ? upstreamPage.value : page.value))
const tablePageSize = computed(() => (upstreamMode.value ? upstreamPageSize.value : pageSize.value))
const tableTotal = computed(() => (upstreamMode.value ? upstreamTotal.value : clientRows.value.length))

function handleTablePage(next: number): void {
  if (upstreamMode.value) {
    void loadUpstream(next)
  } else {
    page.value = next
  }
}

function handleTablePageSize(size: number): void {
  if (upstreamMode.value) {
    upstreamPageSize.value = size
    void loadUpstream(1)
  } else {
    pageSize.value = size
    page.value = 1
  }
}

async function loadUpstream(pageNum: number): Promise<void> {
  const type = submittedType.value
  const job = activeJob.value
  if (!type || !job) return
  const request = ++upstreamRequest
  upstreamLoading.value = true
  upstreamError.value = null
  try {
    const response = await icpApi.list(type, {
      search: job.target.value,
      pageNum,
      pageSize: upstreamPageSize.value,
    })
    if (request !== upstreamRequest) return
    if (response.code !== 200) {
      throw new ApiError(response.code, response.msg ?? response.message ?? '上游返回错误')
    }
    const params = response.params
    if (!Array.isArray(params?.list)) throw new ApiError(502, '上游未返回有效的记录列表')
    upstreamRows.value = (params?.list ?? []).map((row, index) => upstreamRowToView(row, index))
    upstreamTotal.value = params?.total ?? upstreamRows.value.length
    upstreamPage.value = params?.pageNum ?? pageNum
    upstreamPageSize.value = params?.pageSize ?? upstreamPageSize.value
  } catch (cause) {
    if (request !== upstreamRequest) return
    upstreamError.value = cause instanceof ApiError ? cause.message : '读取上游原始分页失败'
    upstreamMode.value = false
  } finally {
    if (request === upstreamRequest) upstreamLoading.value = false
  }
}

function toggleUpstream(value: boolean): void {
  upstreamMode.value = value
  upstreamError.value = null
  if (value) void loadUpstream(1)
  else { ++upstreamRequest; upstreamLoading.value = false }
}

function openEvidence(row: IcpRowView): void {
  activeRecord.value = row.raw
  evidenceShow.value = true
}

function goEntity(): void {
  const job = activeJob.value
  if (!job) return
  const key = job.entityKey || job.normalized || job.target.value
  void router.push({ name: 'entity', params: { key } })
}

function goJobs(): void {
  if (!activeJob.value) return
  void router.push({ name: 'jobs', query: { job: activeJob.value.id } })
}

function fillExample(value: string): void {
  keyword.value = value
  void submit()
}

/* ------------------------------------------------------------------ */
/* 预填：从速查页「再用查询台查这一条」跳过来                          */
/* ------------------------------------------------------------------ */

async function applyPrefill(): Promise<void> {
  const query = route.query
  const value = typeof query.value === 'string' ? query.value : ''
  const institutionId = typeof query.institution === 'string' ? query.institution : ''
  const channelId = typeof query.channel === 'string' ? query.channel : ''
  if (!value && !institutionId) return

  entryMode.value = 'single'
  if (value) keyword.value = value

  if (institutionId) {
    await institutionsStore.ensureLoaded()
    const institution = institutionsStore.find(institutionId)
    const channel = institutionsStore.channelOf(institutionId, channelId)
    // 未接入的口径 source_id 可能是空串，别把空值塞进数据源选择器
    const requested = channel?.sources?.find((source) => source.available && source.id === query.source)
    const source = requested?.id ?? channel?.source_id
    if (source) sourcesSelection.value = [source]
    prefilled.value = institution
      ? `${institution.short}${channel ? ` · ${channel.label}` : ''}`
      : institutionId
  }
}


/* ------------------------------------------------------------------ */
/* 初始化：恢复上次作业（刷新页面不白屏）+ 处理预填                     */
/* ------------------------------------------------------------------ */

onMounted(async () => {
  window.addEventListener('keydown', onGlobalKeydown)
  void sourcesStore.load()
  // 机构目录用于把「哪个源要人工验证码」翻译成「去哪个机构/口径」，后台加载即可
  void institutionsStore.load()
  const restored = route.query.value ? null : await jobsStore.restoreLast()
  if (restored && !activeJobId.value) {
    activeJobId.value = restored.id
    if (!keyword.value) keyword.value = restored.target.value
  }
  await applyPrefill()
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
})
</script>

<template>
  <div class="qq-page">
    <div class="qq-hero">
      <h1>查询工作台</h1>
      <p>
        单条模式：一个查询对象并行检查多个数据源；批量模式：一次提交多条工信部备案查询，最多 200 条。
        想按证照/事项找入口？使用<router-link class="qq-link" :to="{ name: 'quick' }">速查</router-link>。
      </p>
    </div>

    <n-card class="qq-query-card" size="small">
      <n-tabs v-model:value="entryMode" type="line" animated class="qq-entry-tabs">
        <n-tab name="single">
          <span class="qq-tab-label">
            <app-icon :icon="DocumentTextOutline" :size="15" />
            单条聚合
          </span>
        </n-tab>
        <n-tab name="batch">
          <span class="qq-tab-label">
            <app-icon :icon="LayersOutline" :size="15" />
            批量备案
          </span>
        </n-tab>
      </n-tabs>

      <!-- 单条：一个目标 × 多个数据源 -->
      <template v-if="entryMode === 'single'">
        <div class="qq-query-intro">
          <span class="qq-step-number">1</span>
          <div><b>输入一个查询对象</b><span>支持域名、企业名称、统一社会信用代码或备案号</span></div>
          <span v-if="keyword.trim()" class="qq-detected-pill">识别为 {{ targetKindLabel(detected.kind) }}</span>
        </div>
        <div class="qq-query-row">
          <n-select
            v-model:value="selectedType"
            :options="typeOptions"
            class="qq-type-select"
            aria-label="查询类型：自动识别或指定工信部备案类型"
            title="自动识别或指定工信部备案类型"
            :consistent-menu-width="false"
          />
          <n-input
            ref="keywordInput"
            v-model:value="keyword"
            size="large"
            :placeholder="placeholder"
            clearable
            @keyup.enter="submit"
          >
            <template #prefix>
              <app-icon :icon="SearchOutline" :size="18" tone="soft" />
            </template>
            <template #suffix>
              <kbd class="qq-kbd" title="按 / 聚焦输入框">/</kbd>
            </template>
          </n-input>
          <n-button
            type="primary"
            size="large"
            class="qq-submit"
            :loading="jobsStore.submitting"
            :disabled="!keyword.trim()"
            @click="submit"
          >
            查询
            <template #icon>
              <app-icon :icon="ArrowForwardOutline" :size="16" />
            </template>
          </n-button>
        </div>

        <details class="qq-query-advanced">
          <summary>
            <span>查询范围与高级选项</span>
            <span class="qq-advanced-summary">{{ sourceSelectionSummary }} · {{ modeOptions.find((item) => item.value === mode)?.label }}</span>
          </summary>
          <div class="qq-query-options">
            <div class="qq-option">
              <span class="qq-option-label">数据源</span>
              <n-select
                v-model:value="sourcesSelection"
                multiple
                clearable
                :options="sourceOptions"
                :placeholder="`全部源（${sourcesStore.items.length || '—'}）`"
                :max-tag-count="2"
                size="small"
                style="min-width: 240px"
              />
            </div>
            <div class="qq-option">
              <span class="qq-option-label">缓存策略</span>
              <n-select v-model:value="mode" :options="modeOptions" size="small" style="width: 190px" />
            </div>
            <div class="qq-option">
              <span class="qq-option-label">结果页大小</span>
              <n-select v-model:value="pageSize" :options="pageSizeOptions" size="small" style="width: 96px" />
            </div>
          </div>
          <div v-if="keyword.trim()" class="qq-resolved">
            <span class="qq-small qq-soft">本次将按</span>
            <n-tag size="small" :bordered="false" type="info">
              {{ selectedType === 'auto' ? targetKindLabel(detected.kind) : icpTypeLabel(selectedType) }}
            </n-tag>
            <span class="qq-small qq-soft">检索，{{ sourceSelectionSummary }}。</span>
          </div>
        </details>

        <div v-if="prefilled" class="qq-prefilled">
          <span class="qq-accent-badge">已从速查带入：{{ prefilled }}</span>
          <button type="button" class="qq-link qq-small" @click="prefilled = null">取消预填</button>
        </div>

        <div v-if="!activeJob" class="qq-examples">
          <span class="qq-small qq-soft">试试：</span>
          <button type="button" class="qq-example" @click="fillExample('baidu.com')">baidu.com</button>
          <button type="button" class="qq-example" @click="fillExample('北京云启科技有限公司')">北京云启科技有限公司</button>
          <button type="button" class="qq-example" @click="fillExample('91110108MA01ABCD2X')">91110108MA01ABCD2X</button>
          <button type="button" class="qq-example" @click="fillExample('京ICP备10213912号-1')">京ICP备10213912号-1</button>
        </div>
      </template>

      <!-- 批量：当前批量端点是工信部备案，一个关键词创建一个独立作业 -->
      <template v-else>
        <div class="qq-query-intro">
          <span class="qq-step-number">1</span>
          <div><b>批量工信部备案查询</b><span>每行一个域名/名称/备案号；最多 200 条，各自生成独立作业</span></div>
        </div>
        <div class="qq-batch-row">
          <div class="qq-option">
            <span class="qq-option-label">备案类型</span>
            <n-select
              v-model:value="batchType"
              :options="batchTypeOptions"
              size="small"
              style="width: 160px"
            />
          </div>
          <div class="qq-option">
            <span class="qq-option-label">每页</span>
            <n-select v-model:value="pageSize" :options="pageSizeOptions" size="small" style="width: 96px" />
          </div>
          <span class="qq-batch-count">
            <template v-if="batchKeywords.length > BATCH_LIMIT">超过 200 条，请拆分后提交</template>
            <template v-else>已识别 <b>{{ batchKeywords.length }}</b> / {{ BATCH_LIMIT }} 条</template>
          </span>
          <div class="qq-batch-actions">
            <input
              ref="fileInput"
              type="file"
              accept=".txt,.csv,text/plain,text/csv"
              class="qq-file-input"
              @change="onFilePicked"
            />
            <n-button size="small" secondary :loading="importing" @click="pickFile">
              <template #icon>
                <app-icon :icon="CloudUploadOutline" :size="15" />
              </template>
              导入 .txt / .csv
            </n-button>
            <n-button
              size="small"
              secondary
              type="primary"
              :loading="batchSubmitting"
              :disabled="!batchKeywords.length || batchKeywords.length > BATCH_LIMIT || importing || batchSubmitting"
              @click="submitBatch"
            >
              <template #icon>
                <app-icon :icon="ArrowForwardOutline" :size="15" />
              </template>
              {{ batchKeywords.length && batchKeywords.length <= BATCH_LIMIT ? '提交 ' + batchKeywords.length + ' 条' : '提交批量任务' }}
            </n-button>
          </div>
        </div>

        <n-input
          v-model:value="batchText"
          type="textarea"
          class="qq-batch-input"
          :autosize="{ minRows: 7, maxRows: 14 }"
          placeholder="一行一个关键词，例如：&#10;baidu.com&#10;北京云启科技有限公司&#10;91110108MA01ABCD2X&#10;&#10;也可以导入 .txt / .csv（取第一列，自动去掉表头与重复项）"
        />

        <p class="qq-batch-hint qq-small qq-soft">
          批量只调用工信部备案查询，不会自动扩展到其他资质或全体数据源。提交后打开首条进度，其余作业可在「任务队列」统一查看。
        </p>
      </template>
    </n-card>

    <n-alert v-if="batchResult && activeJobId === batchResult.id" type="info" :show-icon="false">
      已提交 {{ batchResult.count }} 个作业。下方仅展示第一条，其他关键词的进度和结果请在任务队列查看。
      <n-button text type="primary" @click="router.push({ name: 'jobs' })">查看任务队列</n-button>
    </n-alert>
    <!-- 进度：每源一张卡，原地展开 -->
    <section v-if="activeJob" class="qq-stack">
      <div class="qq-row-between">
        <div class="qq-row" style="gap: 8px">
          <span class="qq-section-title">查询进度</span>
          <n-tag size="small" :bordered="false" :type="jobStateMeta(activeJob.state).tone">
            {{ jobStateMeta(activeJob.state).label }}
          </n-tag>
          <span class="qq-small qq-soft">
            {{ activeJob.target.value }} · {{ targetKindLabel(activeJob.target.kind) }} ·
            {{ activeJob.sources.length }} 个源
          </span>
          <n-tag v-if="activeJob.stream === 'polling'" size="tiny" :bordered="false" type="warning">
            轮询兜底中
          </n-tag>
          <n-tag v-else-if="activeJob.stream === 'open'" size="tiny" :bordered="false" type="success">实时</n-tag>
        </div>
        <div class="qq-row" style="gap: 6px">
          <n-button
            v-if="failedSourceIds.length > 0"
            size="tiny"
            secondary
            type="primary"
            :loading="retryingAll"
            @click="handleRetryAllFailed"
          >
            <template #icon>
              <app-icon :icon="RefreshOutline" :size="14" />
            </template>
            重试 {{ failedSourceIds.length }} 个失败源
          </n-button>
          <n-button size="tiny" quaternary @click="refreshActive">
            <template #icon>
              <app-icon :icon="RefreshOutline" :size="14" />
            </template>
            刷新
          </n-button>
          <n-button size="tiny" quaternary @click="goJobs">任务队列</n-button>
        </div>
      </div>

      <n-alert v-if="activeJob.streamError" type="warning" :show-icon="false" closable>
        {{ activeJob.streamError }}{{ activeJob.stream === 'polling' ? '（已自动切换到轮询）' : '，可点刷新重试。' }}
      </n-alert>

      <n-alert v-if="captchaTargets.length" type="warning" class="qq-captcha-alert">
        <div class="qq-captcha-alert-row">
          <span>
            有 {{ captchaTargets.length }} 个源需要人工输入验证码（作业模式无法代填）：
            {{ captchaTargets.map((item) => item.label).join('、') }}
          </span>
          <n-button size="tiny" secondary type="primary" @click="goCaptcha(captchaTargets[0])">
            <template #icon>
              <app-icon :icon="ArrowForwardOutline" :size="14" />
            </template>
            {{ captchaTargets[0].institutionId ? '去速查页填验证码' : '去机构速查页' }}
          </n-button>
        </div>
      </n-alert>

      <div class="qq-progress-grid">
        <source-progress-card
          v-for="sourceId in activeJob.sources"
          :key="sourceId"
          :source-id="sourceId"
          :status="activeJob.perSource[sourceId] ?? null"
          :source="sourcesStore.byId[sourceId] ?? null"
          :retrying="retryingSource === sourceId"
          @retry="handleRetrySource"
        />
      </div>
    </section>

    <!-- 结果 -->
    <section v-if="activeJob && (clientRows.length > 0 || isFinished)" class="qq-stack">
      <div class="qq-row-between">
        <div class="qq-row" style="gap: 8px">
          <span class="qq-section-title">查询结果</span>
          <n-tag v-if="upstreamMode || activeJob.recordsReady" size="small" :bordered="false">{{ tableRows.length }} 条记录</n-tag>
          <n-tag v-if="upstreamMode" size="small" :bordered="false" type="warning">上游原始分页</n-tag>
          <span v-if="failedCount" class="qq-small qq-soft">{{ failedCount }} 个源失败，结果可能不完整</span>
        </div>
        <div class="qq-row" style="gap: 10px">
          <label v-if="submittedType" class="qq-switch-label">
            <n-switch size="small" :value="upstreamMode" @update:value="toggleUpstream" />
            <span class="qq-small">上游原始分页</span>
          </label>
          <n-button size="small" secondary @click="goEntity">主体详情</n-button>
        </div>
      </div>

      <n-alert v-if="isFinished && !upstreamMode && uncertain" type="warning" :show-icon="false">
        {{ activeJob.state === 'failed' ? '本次查询失败' : '结果不完整' }}，无法根据现有记录判断资质是否存在。请查看各源提示并复核。
      </n-alert>
      <n-card size="small">
        <n-alert
          v-if="upstreamError"
          type="warning"
          :show-icon="false"
          closable
          class="qq-upstream-error"
          @close="upstreamError = null"
        >
          {{ upstreamError }}
        </n-alert>
        <result-table
          v-if="upstreamMode || activeJob.recordsReady"
          :rows="tableRows"
          :exportable="tableRows.length > 0"
          :loading="upstreamLoading"
          :server-pagination="upstreamMode"
          :page="tablePage"
          :page-size="tablePageSize"
          :total="tableTotal"
          :subject="activeJob?.target.value ?? ''"
          :empty-text="upstreamMode ? '上游本页没有记录' : !activeJob.recordsReady ? '暂未取得作业明细，请刷新' : uncertain ? '暂无可展示记录' : '本次查询范围内未返回记录'"
          @update:page="handleTablePage"
          @update:page-size="handleTablePageSize"
          @inspect="openEvidence"
        />
        <div v-else class="qq-small qq-soft">{{ activeJob.streamError ? '未能取得作业明细，请刷新。' : '正在读取作业明细…' }}</div>
      </n-card>

    </section>

    <evidence-drawer v-model:show="evidenceShow" :record="activeRecord" />
  </div>
</template>

<style scoped>
.qq-entry-tabs {
  margin-bottom: 16px;
}

.qq-entry-tabs :deep(.n-tabs-nav--line-type .n-tabs-tab) {
  font-size: 13px;
}

.qq-tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.qq-query-row {
  display: flex;
  align-items: stretch;
  gap: 10px;
  flex-wrap: wrap;
}

.qq-type-select {
  width: 210px;
  flex: none;
}

.qq-query-row :deep(.n-input) {
  flex: 1;
  min-width: 260px;
}

.qq-submit {
  flex: none;
  min-width: 108px;
}

.qq-query-options {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px dashed var(--qq-border);
}

.qq-option {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qq-option-label {
  font-size: 12px;
  color: var(--qq-text-soft);
  white-space: nowrap;
}

.qq-resolved {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.qq-prefilled {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}

.qq-examples {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.qq-example {
  border: 1px solid var(--qq-border);
  background: var(--qq-surface-2);
  color: var(--qq-text-dim);
  font-family: var(--qq-mono);
  font-size: 11.5px;
  padding: 3px 9px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.qq-example:hover {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
  background: var(--qq-primary-soft);
}

/* 键盘提示：让人知道 `/` 能聚焦输入框 */
.qq-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border: 1px solid var(--qq-border);
  border-radius: 5px;
  background: var(--qq-surface-2);
  color: var(--qq-text-soft);
  font-family: var(--qq-mono);
  font-size: 11px;
  line-height: 1;
}

/* ---------- 明确查询意图 ---------- */
.qq-query-intro { display: flex; align-items: center; gap: 10px; margin: 14px 0 10px; }
.qq-query-intro > div { display: grid; gap: 2px; }
.qq-query-intro b { font-size: 12.5px; font-weight: 650; }
.qq-query-intro span:not(.qq-step-number) { color: var(--qq-text-soft); font-size: 11px; }
.qq-step-number { display: grid; place-items: center; width: 23px; height: 23px; flex: none; border-radius: 50%; background: var(--qq-primary-soft); color: var(--qq-primary); font-size: 11px; font-weight: 700; }
.qq-detected-pill { margin-left: auto; padding: 4px 9px; border-radius: 999px; background: var(--qq-surface-2); color: var(--qq-text-dim); }
.qq-query-advanced { margin-top: 12px; border-top: 1px solid var(--qq-border); }
.qq-query-advanced > summary { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 2px 2px; color: var(--qq-text-dim); font-size: 11.5px; cursor: pointer; list-style-position: inside; }
.qq-advanced-summary { color: var(--qq-text-soft); font-size: 10.5px; }
.qq-query-advanced .qq-query-options { padding: 12px 0 6px; }

/* ---------- 批量 ---------- */

.qq-batch-row {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.qq-batch-count {
  font-size: 12px;
  color: var(--qq-text-soft);
}

.qq-batch-count b {
  color: var(--qq-primary);
  font-size: 14px;
  font-weight: 650;
}

.qq-batch-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.qq-file-input {
  display: none;
}

.qq-batch-input :deep(.n-input__textarea-el) {
  font-family: var(--qq-mono);
  font-size: 12.5px;
  line-height: 1.75;
}

.qq-batch-hint {
  margin: 10px 0 0;
  line-height: 1.65;
}

/* ---------- 进度 / 结果 ---------- */

.qq-progress-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr));
  gap: 14px;
}

.qq-switch-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--qq-text-dim);
  cursor: pointer;
}

.qq-upstream-error {
  margin-bottom: 12px;
}

.qq-captcha-alert-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

@media (max-width: 760px) {
  .qq-query-row :deep(.n-input) { min-width: 0; flex-basis: 100%; }
  .qq-option, .qq-batch-actions, .qq-query-intro, .qq-resolved { flex-wrap: wrap; max-width: 100%; }
  .qq-option :deep(.n-select) { min-width: 0 !important; max-width: 100%; }
  .qq-query-intro > div { flex: 1; }
  .qq-type-select, .qq-submit {
    width: 100%;
  }

  .qq-resolved {
    margin-left: 0;
  }

  .qq-batch-actions {
    margin-left: 0;
    width: 100%;
  }
}
</style>
