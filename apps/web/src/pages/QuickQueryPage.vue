<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import {
  NAlert,
  NButton,
  NCard,
  NDrawer,
  NDrawerContent,
  NInput,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSwitch,
  NTab,
  NTabs,
} from 'naive-ui'

import {
  ArrowBackOutline,
  ArrowForwardOutline,
  EnterOutline,
  GridOutline,
  HourglassOutline,
  InformationCircleOutline,
  LayersOutline,
  RefreshOutline,
  SearchOutline,
  ShieldCheckmarkOutline,
  WarningOutline,
} from '@vicons/ionicons5'

import { ApiError, quickApi } from '@/api'
import type { LicenseRecordWithRaw, QuickError, QuickQueryResponse } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import JsonBlock from '@/components/JsonBlock.vue'
import RecordFields from '@/components/RecordFields.vue'
import ResultTable from '@/components/ResultTable.vue'
import EmptyState from '@/components/EmptyState.vue'
import { useInstitutionsStore } from '@/stores/institutions'
import { useSchemaStore } from '@/stores/schema'
import { useSourcesStore } from '@/stores/sources'
import { defaultSourceOf, resolveChannelSources, sourceModeTags } from '@/utils/channels'
import { toIcpRows, type IcpRowView } from '@/utils/icp'
import { errorKindMeta, incomplete } from '@/utils/errors'

/**
 * `/quick/:institutionId` 单条速查页。
 *
 * 与工作台的根本区别：这里走同步接口（POST /api/quick/...），
 * 一次请求等到源站答复，不建作业、不连 SSE。所以页面只需要管三件事：
 * 口径选择、一次请求的生命周期、结果展示。
 */
const props = defineProps<{ institutionId: string }>()

/** 3 秒是「用户开始怀疑是不是卡住了」的临界点：过了才给验证码求解的解释 */
const PROGRESS_HINT_MS = 3000

const router = useRouter()
const route = useRoute()
const institutions = useInstitutionsStore()
const sources = useSourcesStore()
const schema = useSchemaStore()

const value = ref('')
const channelId = ref('')
/** 三级架构第三层：同一口径下选中的那个数据源 */
const sourceId = ref('')
/** auto = 命中缓存直接返回；打开后跳过缓存强制回源 */
const forceRefresh = ref(false)
const loading = ref(false)
const error = ref<QuickError | null>(null)
const response = ref<QuickQueryResponse | null>(null)
const page = ref(1)
const pageSize = ref(10)

const elapsedMs = ref(0)
const startedAt = ref(0)
let timer: ReturnType<typeof setInterval> | null = null

const rawShow = ref(false)
const rawScope = ref<'raw' | 'record'>('raw')
const rawRecord = ref<LicenseRecordWithRaw | null>(null)

/* ------------------------------------------------------------------ */
/* 人工验证码（error.kind === 'captcha_required'）                      */
/* ------------------------------------------------------------------ */

/**
 * 增值电信这类渠道会让源站吐一张验证码图：后端把会话留在服务端并发回 ticket，
 * 前端只负责「显示图 → 收 code → 带 ticket 再提交一次」。
 *
 * 两个状态很关键：
 * - 输错时后端返回 `blocked` 但 **ticket 依然有效**，所以这里不销毁会话，只清空输入；
 * - 过期（3 分钟）后不能拿旧 ticket 硬试，必须重新发一次不带 ticket 的请求换新图。
 */
const CAPTCHA_TTL_SECONDS = 180

interface CaptchaSession {
  /** 会话票据：随请求回填，不展示给用户 */
  ticket: string
  /** 可直接当 <img src> 的 data URI */
  image: string
  /** 验证码位数（输入框 maxlength） */
  length: number
  hint: string
  message: string
}

const captcha = ref<CaptchaSession | null>(null)
const captchaCode = ref('')
const captchaSubmitting = ref(false)
/** 输错 / 被拦时的就地提示（不覆盖验证码卡片） */
const captchaNotice = ref<string | null>(null)
const captchaLeft = ref(0)
const captchaInputRef = ref<{ focus?: () => void } | null>(null)
let captchaTimer: ReturnType<typeof setInterval> | null = null

const captchaExpired = computed(() => captchaLeft.value <= 0)
const captchaCountdown = computed(() => {
  const total = Math.max(0, captchaLeft.value)
  const minutes = Math.floor(total / 60)
  const seconds = total % 60
  return `${minutes}:${seconds.toString().padStart(2, '0')}`
})

function stopCaptchaTimer(): void {
  if (captchaTimer) clearInterval(captchaTimer)
  captchaTimer = null
}

function startCaptchaTimer(seconds = CAPTCHA_TTL_SECONDS): void {
  stopCaptchaTimer()
  captchaLeft.value = seconds
  captchaTimer = setInterval(() => {
    if (captchaLeft.value <= 1) {
      captchaLeft.value = 0
      stopCaptchaTimer()
      return
    }
    captchaLeft.value -= 1
  }, 1000)
}

/** 提交前 / 换渠道 / 成功时：整体清掉上一轮验证码状态 */
function resetCaptcha(): void {
  stopCaptchaTimer()
  captcha.value = null
  captchaCode.value = ''
  captchaNotice.value = null
  captchaLeft.value = 0
}

function applyCaptcha(err: QuickError): boolean {
  const extra = err.extra ?? {}
  const ticket = typeof extra.ticket === 'string' ? extra.ticket : ''
  const image = typeof extra.image === 'string' ? extra.image : ''
  if (!ticket || !image) return false
  const length = typeof extra.length === 'number' && extra.length > 0 ? extra.length : 6
  captcha.value = {
    ticket,
    image,
    length,
    hint: typeof extra.hint === 'string' ? extra.hint : '',
    message: err.message || '需要输入验证码',
  }
  captchaCode.value = ''
  captchaNotice.value = null
  startCaptchaTimer()
  void nextTick(() => captchaInputRef.value?.focus?.())
  return true
}

const institution = computed(() => institutions.find(props.institutionId))
const channels = computed(() => institution.value?.channels ?? [])
const channel = computed(() => channels.value.find((item) => item.id === channelId.value) ?? null)
const channelAvailable = computed(() => Boolean(channel.value?.available && institution.value?.available))

/**
 * 口径下的数据源列表（三级架构第三层）。
 * 后端没给 `sources[]` 时用 source_id + /api/sources 合成单源，页面逻辑不变。
 */
const channelSourceList = computed(() => resolveChannelSources(channel.value, sources.byId))
const selectedSource = computed(() => channelSourceList.value.find((item) => item.id === sourceId.value) ?? null)
/** 只有一个源时不显示选择器（避免「只有一个选项还要选一下」），改为在结果区标出源名 */
const showSourcePicker = computed(() => channelSourceList.value.length > 1)
/** 选中的源是否可查：机构/口径/源三者任一不可用都不可查 */
const sourceAvailable = computed(() => channelAvailable.value && selectedSource.value?.available !== false)

/** 渠道少用 tabs，多了用下拉 —— 5 个以上 tabs 在窄屏会挤成两行 */
const useTabs = computed(() => channels.value.length > 0 && channels.value.length <= 4)

const channelOptions = computed(() =>
  channels.value.map((item) => ({
    label: item.available ? item.label : `${item.label}（未接入）`,
    value: item.id,
    disabled: !item.available,
  })),
)

const placeholder = computed(() => channel.value?.placeholder ?? '输入要查询的关键词')

/** 示例值直接从 placeholder 里切：示例是契约给的数据，不在前端另抄一份 */
const samples = computed(() =>
  (channel.value?.placeholder ?? '')
    .split(/[或/、,，]/)
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 3),
)

const progressText = computed(() =>
  captchaSubmitting.value
    ? '正在校验验证码并请求源站…'
    : elapsedMs.value >= PROGRESS_HINT_MS
      ? '正在请求源站…（含验证码求解）'
      : '正在请求源站…',
)

const records = computed<LicenseRecordWithRaw[]>(() => response.value?.records ?? [])
const rows = computed<IcpRowView[]>(() => toIcpRows(records.value))
const ok = computed(() => response.value?.ok === true)
const partial = computed(() => incomplete(response.value))
const indexed = computed(() => sources.byId[selectedSource.value?.id ?? '']?.channel === 'index')
const hint = computed(() => {
  const result = response.value
  if (!result) return ''
  if (partial.value) return result.hint || '部分列表或分页未取全，请核对来源。'
  if (result.outcome === 'not_listed') return result.hint || '本次观测未列入该名单。'
  if (records.value.length) return ''
  if (page.value > 1) return '本页没有记录，请返回前一页核对。'
  if (result.outcome === 'snapshot_miss') return result.hint || '历史快照中未查到记录，覆盖范围有限。'
  return result.cached ? '缓存中未查到记录，可刷新来源后复核。' : '本次未查到记录，不能据此判断该主体没有资质。'
})
const hasResult = computed(() => response.value !== null)

const sourceLabel = computed(() => {
  // 后端回的 source_id 才是「这次实际打的是哪个源」；没回时用当前选择
  const id = response.value?.source_id ?? selectedSource.value?.id ?? channel.value?.source_id
  if (!id) return '未知来源'
  return sources.label(id)
})

/** 单一数据源时把源名 + 自动/实时 说明放进结果区标签 */
const sourceModeLabel = computed(() =>
  selectedSource.value ? sourceModeTags(selectedSource.value).join(' · ') : '',
)

const elapsedLabel = computed(() => {
  const ms = response.value?.elapsed_ms
  if (typeof ms !== 'number') return '—'
  return `${(ms / 1000).toFixed(1)}s`
})

/** 后端没给 total 时：满页即认为还有下一页，让分页器至少能往后翻 */
const unknownTotal = computed(() => typeof (response.value?.pagination?.total ?? response.value?.total) !== 'number' ||
  Boolean(response.value?.pagination?.inconsistent || response.value?.pagination?.unknown_total))
const total = computed(() => {
  if (!ok.value) return 0
  const explicit = response.value?.pagination?.total ?? response.value?.total
  if (!unknownTotal.value && typeof explicit === 'number') return explicit
  const got = records.value.length
  const hasMore = got > 0 && got === pageSize.value
  return (page.value - 1) * pageSize.value + got + (hasMore ? 1 : 0)
})

/** 空结果不等于未备案：这类限制必须贴着结果展示，不能只写在文档里 */
const caveats = computed(() => channel.value?.caveats ?? [])

function quickErrorMeta(kind: string | undefined) {
  if (kind === 'unavailable' || kind === 'not_available') {
    return { label: '口径未接入', hint: '该查询口径还没有接入数据源，可先到「数据源」页看已接入的源。', tone: 'warning' as const }
  }
  if (kind === 'bad_request') {
    return { label: '输入不合法', hint: '检查一下关键词格式：域名不带协议头，单位名称用全称。', tone: 'warning' as const }
  }
  return errorKindMeta(kind)
}

function startTimer(): void {
  stopTimer()
  startedAt.value = Date.now()
  elapsedMs.value = 0
  timer = setInterval(() => {
    elapsedMs.value = Date.now() - startedAt.value
  }, 100)
}

function stopTimer(): void {
  if (timer) clearInterval(timer)
  timer = null
}

/**
 * 统一的结果分派：成功 / 需要人工验证码 / 已有会话的输错重试 / 其它错误。
 * 三个入口（首查、带 ticket 提交、换图重发）都走这里，保证状态机只有一份。
 */
function handleResult(result: QuickQueryResponse): void {
  response.value = result
  if (typeof result.elapsed_ms === 'number') elapsedMs.value = result.elapsed_ms

  if (result.ok) {
    resetCaptcha()
    error.value = null
    return
  }

  const err: QuickError = result.error ?? {
    kind: 'parse_error',
    message: '查询失败，且未返回错误详情',
  }

  // 需要人工验证码：显示图 + 输入框，票据只留在内存里
  if (err.kind === 'captcha_required' && applyCaptcha(err)) {
    error.value = null
    return
  }

  // 已有验证码会话时输错：后端明确说 ticket 仍然有效 —— 保留图片、只清输入
  if (captcha.value && (err.kind === 'blocked' || err.kind === 'captcha_failed')) {
    captchaNotice.value = err.message || '验证码未通过，可改一下再提交'
    captchaCode.value = ''
    error.value = null
    void nextTick(() => captchaInputRef.value?.focus?.())
    return
  }

  error.value = err
}

async function submit(targetPage = 1): Promise<void> {
  const keyword = value.value.trim()
  const current = channel.value
  if (!keyword) return
  if (!current || !sourceAvailable.value) return
  if (loading.value) return

  // 新一轮查询：上一轮的验证码会话作废（可能换了关键词，也可能换了渠道）
  const request = ++requestId
  resetCaptcha()
  page.value = targetPage
  loading.value = true
  error.value = null
  response.value = null
  rawRecord.value = null
  startTimer()

  try {
    const result = await quickApi.query(props.institutionId, current.id, {
      value: keyword,
      pageNum: targetPage,
      pageSize: pageSize.value,
      mode: forceRefresh.value ? 'force_refresh' : 'auto',
      // 三级架构：选中的源随请求带走；后端不认识就忽略（兼容老后端）
      source: selectedSource.value?.id,
    })
    if (request === requestId) handleResult(result)
  } catch (cause) {
    if (request !== requestId) return
    // 传输层失败（超时 / 后端不可达）也归一到同一个错误展示位
    error.value = {
      kind: cause instanceof ApiError && cause.isNetworkError ? 'timeout' : 'parse_error',
      message: cause instanceof Error ? cause.message : '请求源站失败',
    }
  } finally {
    if (request === requestId) {
      loading.value = false
      elapsedMs.value = Date.now() - startedAt.value
      stopTimer()
    }
  }
}

/** 带 ticket + code 再提交一次（输错时保留会话，只有「换图 / 过期」才重新取） */
async function submitCaptcha(): Promise<void> {
  const session = captcha.value
  const keyword = value.value.trim()
  if (!session || !keyword || captchaSubmitting.value || loading.value) return
  if (captchaExpired.value) {
    captchaNotice.value = '验证码已过期，点「已过期，重新获取」换一张再提交'
    return
  }
  const code = captchaCode.value.trim()
  if (!code) {
    captchaNotice.value = '请先输入图中的验证码'
    return
  }

  const request = ++requestId
  captchaSubmitting.value = true
  loading.value = true
  captchaNotice.value = null
  error.value = null
  rawRecord.value = null
  startTimer()
  try {
    const result = await quickApi.query(props.institutionId, channelId.value, {
      value: keyword,
      ticket: session.ticket,
      code,
      pageNum: page.value,
      pageSize: pageSize.value,
      mode: forceRefresh.value ? 'force_refresh' : 'auto',
      source: selectedSource.value?.id,
    })
    if (request === requestId) handleResult(result)
  } catch (cause) {
    if (request !== requestId) return
    error.value = {
      kind: cause instanceof ApiError && cause.isNetworkError ? 'timeout' : 'parse_error',
      message: cause instanceof Error ? cause.message : '提交验证码失败',
    }
  } finally {
    if (request === requestId) captchaSubmitting.value = false
    if (request === requestId) {
      loading.value = false
      elapsedMs.value = Date.now() - startedAt.value
      stopTimer()
    }
  }
}

/** 换一张 / 过期重取：清掉会话后重新发一次「不带 ticket」的首查请求 */
function refreshCaptcha(): void {
  if (loading.value || captchaSubmitting.value) return
  resetCaptcha()
  void submit(page.value)
}

function openRaw(record: LicenseRecordWithRaw | null = null): void {
  rawRecord.value = record
  rawScope.value = record ? 'record' : response.value?.raw != null ? 'raw' : 'record'
  rawShow.value = true
}

function handleRowClick(row: IcpRowView): void {
  openRaw(row.raw)
}

function handlePage(next: number): void {
  void submit(next)
}

function handlePageSize(size: number): void {
  pageSize.value = size
  void submit(1)
}

function goConsole(): void {
  void router.push({
    name: 'console',
    query: {
      value: value.value.trim(),
      institution: props.institutionId,
      channel: channelId.value,
      source: selectedSource.value?.id,
    },
  })
}

function goBack(): void {
  void router.push({ name: 'quick' })
}

function initChannel(): void {
  // 从工作台「去速查页填验证码」跳过来时会带 ?channel=，优先按它定位口径
  const next = institutions.defaultChannel(institution.value)
  const preset = typeof route.query.channel === 'string' ? route.query.channel : ''
  const presetChannel = channels.value.find((item) => item.id === preset && item.available) ?? null
  const keep = channels.value.find((item) => item.id === channelId.value)
  channelId.value = presetChannel?.id ?? keep?.id ?? next?.id ?? ''
  syncSource()
}

/** 换口径后数据源列表会变：能保留就保留，否则回到第一个 available 的源 */
function syncSource(): void {
  const list = channelSourceList.value
  const keep = list.find((item) => item.id === sourceId.value && item.available)
  sourceId.value = keep?.id ?? defaultSourceOf(list)?.id ?? ''
}

/** 重新聚焦输入框：从结果里再查第二个关键词时不必先点一下 */
const searchInput = ref<{ focus?: () => void } | null>(null)

function onGlobalKeydown(event: KeyboardEvent): void {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return
  const target = event.target as HTMLElement | null
  const tag = target?.tagName?.toLowerCase() ?? ''
  if (tag === 'input' || tag === 'textarea' || tag === 'select' || target?.isContentEditable) return
  if (event.key !== '/') return
  event.preventDefault()
  searchInput.value?.focus?.()
}

watch(
  () => institution.value?.label,
  (label) => {
    if (label) document.title = `${institution.value?.short ?? label} · 单条速查 · QualiQuery`
  },
  { immediate: true },
)

watch(
  () => props.institutionId,
  () => {
    value.value = ''
    response.value = null
    error.value = null
    resetCaptcha()
    initChannel()
  },
)

let requestId = 0
watch([value, channelId, sourceId, () => props.institutionId], () => {
  ++requestId
  stopTimer()
  loading.value = false
  captchaSubmitting.value = false
  resetCaptcha()
  response.value = null
  error.value = null
  rawRecord.value = null
  rawShow.value = false
  page.value = 1
}, { flush: 'sync' })

watch(channelId, syncSource)
watch(institution, (current) => { if (current) initChannel() })

onMounted(async () => {
  window.addEventListener('keydown', onGlobalKeydown)
  void sources.load()
  // 列定义只拉一次，缓存到 pinia；接口没上线时 store 会退回内置定义并亮降级提示
  void schema.ensureLoaded()
  await institutions.ensureLoaded()
  initChannel()
  // 历史导航或打开分享链接只预填，显式点击后才请求外部数据。
  const preset = typeof route.query.value === 'string' ? route.query.value.trim() : ''
  if (preset) value.value = preset
})

onBeforeUnmount(() => {
  ++requestId
  window.removeEventListener('keydown', onGlobalKeydown)
  stopTimer()
  stopCaptchaTimer()
})
</script>

<template>
  <div class="qq-page qq-quick-detail">
    <header class="qq-quick-nav">
      <button type="button" class="qq-back" @click="goBack">
        <app-icon :icon="ArrowBackOutline" :size="15" />
        <span>机构速查</span>
      </button>
      <span class="qq-quick-crumb qq-soft qq-small">速查 / {{ institution?.short ?? institutionId }}</span>
    </header>

    <n-card v-if="!institution" size="small">
      <div class="qq-missing">
        <app-icon :icon="WarningOutline" :size="20" tone="warning" />
        <div v-if="institutions.loading" class="qq-missing-title">正在读取机构目录…</div>
        <div v-else-if="institutions.error" class="qq-missing-title">{{ institutions.error }}</div>
        <div v-else class="qq-missing-title">没有找到机构「{{ institutionId }}」</div>
        <p class="qq-small qq-soft">
          机构目录来自 GET /api/institutions；如果后端刚加了机构，刷新一次即可。
        </p>
        <div class="qq-row">
          <n-button size="small" secondary @click="goBack">返回机构列表</n-button>
          <n-button size="small" quaternary @click="institutions.load(true)">重新加载</n-button>
        </div>
      </div>
    </n-card>

    <template v-else>
      <section class="qq-quick-head">
        <div class="qq-quick-head-main">
          <div class="qq-quick-title-row">
            <h1>{{ institution.label }}</h1>
            <span class="qq-quick-short qq-soft">{{ institution.short }}</span>
            <span v-if="!institution.available" class="qq-muted-badge">未接入</span>
          </div>
          <p>{{ institution.desc }}。选择查询口径和数据源后，输入关键词进行单条查询。</p>
        </div>
        <button type="button" class="qq-console-link" @click="goConsole">
          <app-icon :icon="GridOutline" :size="14" />
          <span>需要批量或多源聚合？去工作台</span>
          <app-icon :icon="ArrowForwardOutline" :size="13" />
        </button>
      </section>

      <n-card size="small" class="qq-query-card">
        <div class="qq-channel-switch">
          <span class="qq-field-label">查询口径</span>
          <n-tabs
            v-if="useTabs"
            :value="channelId"
            type="line"
            animated
            class="qq-channel-tabs"
            @update:value="(next: string) => (channelId = next)"
          >
            <n-tab
              v-for="item in channels"
              :key="item.id"
              :name="item.id"
              :disabled="!item.available || !institution.available"
            >
              {{ item.label }}
            </n-tab>
          </n-tabs>
          <n-select
            v-else
            :value="channelId"
            :options="channelOptions"
            class="qq-channel-select"
            :placeholder="channels.length ? '选择查询口径' : '该机构没有公开口径'"
            @update:value="(next: string) => (channelId = next)"
          />
          <span v-if="channel" class="qq-channel-desc qq-small qq-soft">{{ channel.desc }}</span>
        </div>

        <!--
          三级架构第三层：数据源。
          同一个口径可能既能打工信部实时接口，也能走重庆信用中国的旁路；
          只有一个源时不出选择器，把源名交给结果区标签。
        -->
        <div v-if="channelSourceList.length" class="qq-source-switch">
          <span class="qq-field-label">数据源</span>
          <n-radio-group
            v-if="showSourcePicker"
            :value="sourceId"
            size="small"
            class="qq-source-group"
            @update:value="(next: string) => (sourceId = next)"
          >
            <n-radio-button
              v-for="item in channelSourceList"
              :key="item.id"
              :value="item.id"
              :disabled="!item.available || loading"
              :title="item.note ?? item.label"
            >
              <span class="qq-source-name">{{ item.label }}</span>
              <span v-for="flag in sourceModeTags(item)" :key="flag" class="qq-source-flag">{{ flag }}</span>
            </n-radio-button>
          </n-radio-group>
          <span v-else class="qq-source-single">
            <span class="qq-source-name">{{ channelSourceList[0].label }}</span>
            <span v-for="flag in sourceModeTags(channelSourceList[0])" :key="flag" class="qq-source-flag">{{ flag }}</span>
          </span>
          <span v-if="selectedSource?.note" class="qq-source-note qq-small qq-soft">{{ selectedSource.note }}</span>
        </div>

        <div class="qq-search-row">
          <n-input
            ref="searchInput"
            v-model:value="value"
            size="large"
            class="qq-search-input"
            :placeholder="placeholder"
            :disabled="!sourceAvailable || loading"
            autofocus
            clearable
            @keyup.enter="submit(1)"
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
            class="qq-search-button"
            :loading="loading"
            :disabled="!sourceAvailable || !value.trim()"
            @click="submit(1)"
          >
            查询
            <template #icon>
              <app-icon :icon="ArrowForwardOutline" :size="16" />
            </template>
          </n-button>
        </div>

        <div v-if="!sourceAvailable" class="qq-channel-off">
          <app-icon :icon="InformationCircleOutline" :size="15" tone="warning" />
          <span v-if="!channelAvailable">该口径尚未接入，查询不可用。可以去工作台查看已接入的数据源。</span>
          <span v-else>选中的数据源当前不可用，换一个数据源或去工作台查看已接入的源。</span>
        </div>

        <div v-if="!hasResult && !loading && samples.length" class="qq-samples">
          <span class="qq-small qq-soft">试试：</span>
          <button
            v-for="sample in samples"
            :key="sample"
            type="button"
            class="qq-sample"
            @click="value = sample"
          >
            {{ sample }}
          </button>
        </div>

        <div class="qq-cache-row">
          <label v-if="!indexed" class="qq-cache-toggle">
            <n-switch v-model:value="forceRefresh" size="small" :disabled="loading" />
            <span class="qq-small">跳过缓存，强制回源</span>
          </label>
          <span class="qq-cache-hint qq-small qq-soft">
            {{ indexed ? '仅检索本地索引，覆盖范围取决于最近一次更新。' : forceRefresh ? '下次查询将跳过缓存。' : '默认优先读取缓存。' }}
          </span>
        </div>

        <div v-if="caveats.length" class="qq-caveats">
          <app-icon :icon="InformationCircleOutline" :size="14" tone="soft" />
          <span class="qq-small qq-soft">{{ caveats.join('；') }}</span>
        </div>
      </n-card>

      <!--
        人工验证码：源站要求输入图里的字符。
        后端已经把会话留在服务端，前端只需要「显示图 → 收 code → 带 ticket 再提交一次」。
      -->
      <n-card v-if="captcha" size="small" class="qq-captcha-card">
        <div class="qq-captcha-head">
          <app-icon :icon="ShieldCheckmarkOutline" :size="16" tone="warning" />
          <span class="qq-captcha-title">该渠道需要人工验证码</span>
          <span class="qq-captcha-ttl" :class="{ 'is-expired': captchaExpired }">
            {{ captchaExpired ? '已过期' : `剩余 ${captchaCountdown}` }}
          </span>
        </div>

        <p class="qq-captcha-desc qq-small qq-soft">
          {{ captcha.message }}。填入下图中的字符后提交即可继续；同一张图可以重试。
        </p>

        <div class="qq-captcha-body">
          <button
            type="button"
            class="qq-captcha-imgbtn"
            :title="captchaExpired ? '已验证码过期，点击重新获取' : '点击换一张'"
            @click="refreshCaptcha"
          >
            <img class="qq-captcha-img" :src="captcha.image" alt="需要人工输入的验证码图片" />
          </button>

          <div class="qq-captcha-side">
            <span v-if="captcha.hint" class="qq-captcha-hint qq-small qq-soft">{{ captcha.hint }}</span>
            <div class="qq-captcha-form">
              <n-input
                ref="captchaInputRef"
                v-model:value="captchaCode"
                class="qq-captcha-input"
                size="large"
                :maxlength="captcha.length"
                :disabled="captchaExpired || captchaSubmitting"
                placeholder="输入验证码"
                autofocus
                @keyup.enter="submitCaptcha"
              />
              <n-button
                type="primary"
                size="large"
                :loading="captchaSubmitting"
                :disabled="captchaExpired || !captchaCode.trim()"
                @click="submitCaptcha"
              >
                提交
              </n-button>
              <n-button quaternary :disabled="captchaSubmitting" @click="refreshCaptcha">
                <template #icon>
                  <app-icon :icon="RefreshOutline" :size="15" />
                </template>
                {{ captchaExpired ? '已过期，重新获取' : '换一张' }}
              </n-button>
            </div>
            <p v-if="captchaNotice" class="qq-captcha-notice">{{ captchaNotice }}</p>
          </div>
        </div>
      </n-card>

      <!-- 进度：3 秒后给出「在过验证码」的解释和实时计时，避免只转圈 -->
      <n-card v-if="loading" size="small" class="qq-progress-card">
        <div class="qq-progress-head">
          <app-icon :icon="HourglassOutline" :size="16" tone="primary" />
          <span class="qq-progress-text">{{ progressText }}</span>
          <span v-if="elapsedMs >= PROGRESS_HINT_MS" class="qq-progress-timer qq-mono">
            已耗时 {{ (elapsedMs / 1000).toFixed(1) }}s
          </span>
        </div>
        <div class="qq-progress-bar" aria-hidden="true"><span /></div>
        <p class="qq-progress-note qq-small qq-soft">
          源站需要现场过验证码，单次通常 8–40 秒。请保持页面打开，不要重复提交。
        </p>
      </n-card>

      <n-alert v-if="error" :type="quickErrorMeta(error.kind).tone === 'error' ? 'error' : 'warning'" :show-icon="true">
        <div class="qq-error-title">
          <app-icon :icon="WarningOutline" :size="15" :tone="quickErrorMeta(error.kind).tone === 'error' ? 'danger' : 'warning'" />
          <span>{{ quickErrorMeta(error.kind).label }}</span>
          <span class="qq-mono qq-soft qq-small">{{ error.kind }}</span>
        </div>
        <p class="qq-error-msg">{{ error.message }}</p>
        <p class="qq-small qq-soft">{{ quickErrorMeta(error.kind).hint }}</p>
      </n-alert>

      <section v-if="ok && hasResult" class="qq-stack">
        <div class="qq-row-between">
          <div class="qq-row" style="gap: 8px">
            <span class="qq-section-title">查询结果</span>
            <span class="qq-result-tag">耗时 {{ elapsedLabel }}</span>
            <span class="qq-result-tag">
              来源：{{ sourceLabel }}<template v-if="sourceModeLabel"> · {{ sourceModeLabel }}</template>
            </span>
            <span v-if="!showSourcePicker && channel" class="qq-result-tag">渠道：{{ channel.label }}</span>
            <span class="qq-result-tag" :class="{ 'is-accent': response?.cached }">
              {{ indexed ? '本地索引' : response?.cached ? '缓存' : '本次请求' }}
            </span>
            <span class="qq-small qq-soft">{{ records.length }} 条</span>
          </div>
          <div class="qq-row" style="gap: 8px">
            <n-button v-if="records.length || response?.raw != null" size="small" secondary @click="openRaw(null)">
              <template #icon>
                <app-icon :icon="LayersOutline" :size="15" />
              </template>
              查看全部字段
            </n-button>
            <n-button size="small" quaternary @click="goConsole">
              <template #icon>
                <app-icon :icon="EnterOutline" :size="15" />
              </template>
              再用查询台查这一条
            </n-button>
          </div>
        </div>

        <n-alert v-if="hint" :type="partial ? 'warning' : 'info'" :show-icon="false">
          <strong v-if="partial">结果不完整 · </strong>{{ hint }}
          <div v-if="caveats.length">{{ caveats.join('；') }}</div>
        </n-alert>
        <n-card v-if="records.length || page > 1" size="small">
          <result-table
            :rows="rows"
            :loading="loading"
            :server-pagination="true"
            :page="page"
            :page-size="pageSize"
            :total="total"
            :unknown-total="unknownTotal"
            :subject="value.trim()"
            empty-text="本页无可展示记录"
            @update:page="handlePage"
            @update:page-size="handlePageSize"
            @inspect="handleRowClick"
          />
        </n-card>

      </section>

      <n-card v-else-if="!loading && !hasResult && !institution.available" size="small">
        <empty-state :description="`${institution.label} 尚未接入：接入后会在这里提供单条速查`">
          <template #action>
            <n-button size="small" secondary @click="goBack">看看已接入的机构</n-button>
          </template>
        </empty-state>
      </n-card>
    </template>

    <n-drawer v-model:show="rawShow" width="min(640px, 100vw)" placement="right">
      <n-drawer-content title="查看全部字段" closable :native-scrollbar="false">
        <div v-if="response" class="qq-raw">
          <div class="qq-raw-head">
            <n-radio-group v-if="rawRecord || response.raw != null" v-model:value="rawScope" size="small">
              <n-radio-button v-if="response.raw != null" value="raw">上游原始响应</n-radio-button>
              <n-radio-button value="record" :disabled="!rawRecord">单条记录（逐字段）</n-radio-button>
            </n-radio-group>
            <span class="qq-small qq-soft">
              {{ rawScope === 'raw' ? '源站返回的完整结构，未经规范化' : rawRecord ? '规范化后的单条记录，逐字段可复制' : '未附上游原文，以下为本页规范化记录' }}
            </span>
          </div>
          <record-fields v-if="rawScope === 'record' && rawRecord" :record="rawRecord" />
          <json-block v-else :value="rawScope === 'raw' ? response.raw : (rawRecord ?? records)" label="复制 JSON" :max-height="560" />
        </div>
        <empty-state v-else description="还没有查询结果" />
      </n-drawer-content>
    </n-drawer>
  </div>
</template>

<style scoped>
.qq-quick-detail {
  max-width: 1240px;
  gap: 18px;
}

.qq-quick-nav {
  display: flex;
  align-items: center;
  gap: 12px;
}

.qq-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: none;
  background: transparent;
  color: var(--qq-text-dim);
  font-size: 12.5px;
  font-family: inherit;
  padding: 4px 0;
  cursor: pointer;
  transition: color 0.15s ease;
}

.qq-back:hover {
  color: var(--qq-primary);
}

.qq-quick-crumb {
  font-family: var(--qq-mono);
}

.qq-quick-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}

.qq-quick-title-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.qq-quick-title-row h1 {
  margin: 0;
  font-size: 23px;
  font-weight: 660;
  letter-spacing: -0.02em;
}

.qq-quick-short {
  font-size: 12px;
}

.qq-quick-head-main p {
  margin: 0;
  max-width: 700px;
  font-size: 13px;
  line-height: 1.75;
  color: var(--qq-text-dim);
}

.qq-console-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--qq-border);
  background: var(--qq-surface-2);
  color: var(--qq-text-dim);
  font-size: 12px;
  font-family: inherit;
  padding: 5px 11px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.16s ease;
  white-space: nowrap;
}

.qq-console-link:hover {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
  background: var(--qq-primary-soft);
}

.qq-channel-switch {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--qq-border);
}

.qq-field-label {
  font-size: 11.5px;
  color: var(--qq-text-soft);
  white-space: nowrap;
}

.qq-channel-tabs {
  margin-bottom: -14px;
  padding-bottom: 0;
  min-width: 0;
  flex: 1;
}

.qq-channel-tabs :deep(.n-tabs-nav--line-type .n-tabs-tab) {
  font-size: 13px;
}

.qq-channel-select {
  width: 260px;
}

.qq-channel-desc {
  margin-left: auto;
}

/* ---------------- 数据源（三级架构第三层） ---------------- */

.qq-source-switch {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 12px;
}

.qq-source-group :deep(.n-radio-button) {
  font-size: 12px;
}

.qq-source-group :deep(.n-radio-button__label) {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.qq-source-name {
  white-space: nowrap;
}

.qq-source-flag {
  font-size: 10.5px;
  line-height: 1.5;
  padding: 0 5px;
  border-radius: 4px;
  /* 选中态按钮底色是主色，标签必须跟 currentColor 走，否则深色下会「看不见」 */
  border: 1px solid currentColor;
  color: inherit;
  opacity: 0.8;
  white-space: nowrap;
}

.qq-source-single {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.qq-source-note {
  margin-left: auto;
  max-width: 520px;
  line-height: 1.5;
}

.qq-search-row {
  display: flex;
  align-items: stretch;
  gap: 10px;
  margin-top: 16px;
}

.qq-search-input {
  flex: 1;
  min-width: 240px;
}

.qq-search-input :deep(.n-input__input-el) {
  font-size: 15px;
}

.qq-search-input :deep(.n-input) {
  border-radius: 10px;
}

.qq-search-button {
  flex: none;
  min-width: 112px;
}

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

.qq-channel-off {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 12px;
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.qq-samples {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.qq-sample {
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

.qq-sample:hover {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
  background: var(--qq-primary-soft);
}

.qq-caveats {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--qq-border);
  line-height: 1.6;
}

.qq-cache-row {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin-top: 14px;
}

.qq-cache-toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  color: var(--qq-text-dim);
}

.qq-cache-hint {
  padding-left: 14px;
  border-left: 1px solid var(--qq-border);
  line-height: 1.6;
}

.qq-progress-card {
  border-color: var(--qq-primary-edge);
}

/* ---------------- 人工验证码 ---------------- */

.qq-captcha-card {
  border-color: var(--qq-accent-edge);
}

.qq-captcha-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qq-captcha-title {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.qq-captcha-ttl {
  margin-left: auto;
  font-family: var(--qq-mono);
  font-size: 12px;
  color: var(--qq-accent);
  padding: 1px 8px;
  border-radius: 999px;
  border: 1px solid var(--qq-accent-edge);
  background: var(--qq-accent-soft);
}

.qq-captcha-ttl.is-expired {
  color: var(--qq-text-soft);
  border-color: var(--qq-border);
  background: var(--qq-surface-2);
}

.qq-captcha-desc {
  margin: 8px 0 0;
  line-height: 1.65;
}

.qq-captcha-body {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  margin-top: 14px;
}

.qq-captcha-imgbtn {
  padding: 0;
  border: none;
  background: none;
  cursor: pointer;
  flex: none;
  line-height: 0;
}

/* 原图约 140×23，这里按 3 倍显示；pixelated 保证放大后不糊成一团 */
.qq-captcha-img {
  width: 420px;
  max-width: 100%;
  height: auto;
  display: block;
  border-radius: 8px;
  border: 1px solid var(--qq-border);
  background: var(--qq-surface);
  image-rendering: pixelated;
  transition: border-color 0.15s ease;
}

.qq-captcha-imgbtn:hover .qq-captcha-img {
  border-color: var(--qq-primary-edge);
}

.qq-captcha-side {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 260px;
  flex: 1;
}

.qq-captcha-hint {
  line-height: 1.6;
}

.qq-captcha-form {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.qq-captcha-input {
  width: 200px;
  flex: none;
}

.qq-captcha-input :deep(.n-input__input-el) {
  font-family: var(--qq-mono);
  font-size: 17px;
  letter-spacing: 0.22em;
}

.qq-captcha-notice {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--qq-warning);
}

.qq-progress-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qq-progress-text {
  font-size: 13px;
  font-weight: 500;
}

.qq-progress-timer {
  margin-left: auto;
  color: var(--qq-primary);
  font-size: 12.5px;
}

.qq-progress-bar {
  margin-top: 12px;
  height: 3px;
  border-radius: 999px;
  background: var(--qq-surface-2);
  overflow: hidden;
}

.qq-progress-bar span {
  display: block;
  width: 34%;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--qq-primary), var(--qq-accent));
  animation: qq-quick-bar 1.3s ease-in-out infinite;
}

@keyframes qq-quick-bar {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(320%);
  }
}

.qq-progress-note {
  margin: 10px 0 0;
  line-height: 1.6;
}

.qq-error-title {
  display: flex;
  align-items: center;
  gap: 7px;
  font-weight: 600;
  font-size: 13px;
}

.qq-error-msg {
  margin: 6px 0 2px;
  font-size: 12.5px;
  line-height: 1.65;
}

.qq-result-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 6px;
  border: 1px solid var(--qq-border);
  background: var(--qq-surface-2);
  color: var(--qq-text-dim);
  font-size: 11.5px;
  line-height: 1.7;
  white-space: nowrap;
}

.qq-result-tag.is-accent {
  border-color: var(--qq-accent-edge);
  background: var(--qq-accent-soft);
  color: var(--qq-accent);
  font-weight: 600;
}

.qq-missing {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 30px 16px;
  text-align: center;
}

.qq-missing-title {
  font-size: 14px;
  font-weight: 600;
}

.qq-missing p {
  margin: 0 0 6px;
  line-height: 1.7;
}

.qq-raw {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.qq-raw-head {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

@media (max-width: 860px) {
  .qq-channel-desc {
    margin-left: 0;
  }

  .qq-source-note {
    margin-left: 0;
    max-width: 100%;
  }

  .qq-channel-select {
    width: 100%;
  }

  .qq-search-row {
    flex-direction: column;
  }

  .qq-search-button {
    width: 100%;
  }
}
</style>
