<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import { NAlert, NButton, NCard, NInput, useMessage } from 'naive-ui'

import {
  ArrowForwardOutline,
  CopyOutline,
  DownloadOutline,
  FunnelOutline,
  PrintOutline,
  SearchOutline,
  SparklesOutline,
  TimeOutline,
} from '@vicons/ionicons5'

import { ApiError, historyApi } from '@/api'
import type { EntityLookupResponse, HistoryItem, LicenseRecordWithRaw } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'
import EvidenceDrawer from '@/components/EvidenceDrawer.vue'
import PageHeader from '@/components/PageHeader.vue'
import { categoryMeta } from '@/utils/category'
import { detectTarget, targetKindLabel } from '@/utils/detect'
import { entityApi, hasSnapshot, type EntityPlan } from '@/components/entity/entityClient'
import { downloadHtmlReport } from '@/components/entity/exportHtml'
import EntityCard from '@/components/entity/EntityCard.vue'
import EntityGroupTable from '@/components/entity/EntityGroupTable.vue'
import EntityMissingList from '@/components/entity/EntityMissingList.vue'
import EntityOverview from '@/components/entity/EntityOverview.vue'
import EntitySnapshot from '@/components/entity/EntitySnapshot.vue'
import EntityProgress from '@/components/entity/EntityProgress.vue'
import EntitySkippedList from '@/components/entity/EntitySkippedList.vue'
import EntityZeroResult from '@/components/entity/EntityZeroResult.vue'
import { buildCoverage, buildGroups, buildMissing, buildOverview } from '@/components/entity/grouping'
import { buildSkips, humanizeSkipReason } from '@/components/entity/skips'
import {
  coverageText,
  entityTitle,
  fallbackMarkdown,
  markdownFilename,
  reportDocumentTitle,
  summaryText,
} from '@/components/entity/text'
import { useInstitutionsStore } from '@/stores/institutions'
import { useSchemaStore } from '@/stores/schema'
import { formatDateTime, formatRelative } from '@/utils/datetime'
import { downloadText } from '@/utils/export'
import { copyText } from '@/utils/format'
import type { IcpRowView } from '@/utils/icp'

// 口径预览仅供参考，实际覆盖按报告的 channels 和 skipped 结算。
const route = useRoute()
const router = useRouter()
const message = useMessage()
const institutions = useInstitutionsStore()
const schema = useSchemaStore()

/** 示例值：三个输入形态各给一个，用户一眼就知道这个框吃哪种输入 */
const SAMPLES = ['深圳市腾讯计算机系统有限公司', 'baidu.com', '91500107663584502W'] as const

const keyword = ref('')
const loading = ref(false)
const loadingElapsedMs = ref(0)
const result = ref<EntityLookupResponse | null>(null)
const errorText = ref<string | null>(null)
const inputError = ref<string | null>(null)
const detailOpen = ref(false)
const archived = ref(false)
const readingSnapshot = ref(false)
let requestSequence = 0
const historyItems = ref<HistoryItem[]>([])

/** 零结果态默认收起未取到明细（十几条「无记录」不值得铺满屏） */
const missingOpen = ref(false)
/** 概览里「只看可能不相关」筛选 */
const unrelatedOnly = ref(false)
/** 打印态（matchMedia('print') 驱动：浏览器 Ctrl+P 与 Playwright emulate_media 都能命中） */
const printing = ref(false)

/** 上一次真正发出去的查询词：URL 回填时用它判断「要不要重发」 */
const lastRequested = ref('')

const inspectShow = ref(false)
const inspectRecord = ref<LicenseRecordWithRaw | null>(null)
const evidenceNote = ref('')

let timer: ReturnType<typeof setInterval> | null = null
let startedAt = 0
let printMedia: MediaQueryList | null = null

const groups = computed(() => buildGroups(result.value))
const missing = computed(() => buildMissing(result.value))
const coverage = computed(() => buildCoverage(result.value))
const overview = computed(() => buildOverview(result.value))
const skips = computed(() => buildSkips(result.value, institutions.items))
const hasAnyChannel = computed(() => (result.value?.channels?.length ?? 0) > 0)

/** 零结果：没有一条记录（不是「没查到」，页面要给出三种原因和下一步） */
const isZeroResult = computed(
  () => Boolean(result.value) && overview.value.totalRecords === 0 && groups.value.length === 0,
)

/** 「只看可能不相关」时只保留有非精确匹配行的机构 */
const visibleGroups = computed(() =>
  unrelatedOnly.value && !printing.value ? groups.value.filter((group) => group.unrelatedCount > 0) : groups.value,
)

const missingExpanded = computed(() => missingOpen.value || printing.value)

const inputKind = computed(() => detectTarget(keyword.value).kind)
const categories = ref<string[]>([])
const catalog = ref<Record<string, string>>({})
const preview = ref<EntityPlan>()
const scopeOpen = ref(false)
const scopeLabel = computed(() => categories.value.length
  ? categories.value.map(id => categoryMeta(id).short).join('、')
  : '全部适用类别')
const planError = ref(false)
watch([inputKind, categories], async ([kind, selected], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  preview.value = undefined
  planError.value = false
  inputError.value = null
  try {
    const plan = await entityApi.plan(kind, selected)
    if (stale) return
    if (typeof plan?.planned !== 'number' || !Array.isArray(plan.skipped)) throw new Error('invalid plan')
    preview.value = plan
    catalog.value = plan.categories ?? {}
  } catch {
    if (!stale) planError.value = true
  }
}, { immediate: true })

function toggleCategory(id: string) {
  categories.value = categories.value.includes(id)
    ? categories.value.filter(key => key !== id)
    : [...categories.value, id]
}

function retryReport() {
  if (!result.value) return
  categories.value = result.value.filtered_categories ?? []
  void runLookup(result.value.query)
}

function startTimer(): void {
  stopTimer()
  startedAt = Date.now()
  loadingElapsedMs.value = 0
  timer = setInterval(() => {
    loadingElapsedMs.value = Date.now() - startedAt
  }, 150)
}

function stopTimer(): void {
  if (timer) clearInterval(timer)
  timer = null
}

function openHistory(item: HistoryItem): void {
  if (hasSnapshot(item)) {
    void router.push({ name: 'entity-lookup', query: { snapshot: String(item.id) } })
  } else {
    keyword.value = item.keyword
    message.info('这条历史只有摘要，已填入查询词。点击全查可重新查询。')
  }
}

async function loadHistory(): Promise<void> {
  try {
    const response = await historyApi.list({ type: 'entity', limit: 24 })
    historyItems.value = (response.items ?? []).filter((item) => item.keyword)
  } catch {
    // 历史接口挂了不该挡住主流程：只是少一个复用入口
    historyItems.value = []
  }
}

/**
 * 整次查询失败的文案。
 *
 * 404 / 405 在联调期有明确含义：后端还没实现这个端点（静态站点托管对 POST 回 405），
 * 直接把 `Method Not Allowed` 丢给用户读不出任何信息，所以这里翻译一次。
 */
function lookupErrorText(cause: unknown): string {
  if (!(cause instanceof ApiError)) return '未连接到查询服务，请确认服务已启动后再试。'
  if (cause.code === 404 || cause.code === 405) return '当前服务不支持一键全查，请检查服务版本。'
  return cause.message
}

/**
 * 跑一次全查。
 *
 * 空输入不走请求（后端一定会 400）；失败时清空旧结果，避免用户把上一次的
 * 结果当成这一次的。
 */
async function runLookup(raw: string, snapshotId?: string): Promise<void> {
  const value = String(raw ?? '').trim()
  if (!value && !snapshotId) {
    inputError.value = '请先输入公司名称、域名或统一社会信用代码'
    return
  }
  if (!snapshotId && categories.value.length && !Object.keys(catalog.value).length) {
    inputError.value = '当前服务无法确认指定范围，请检查服务版本或刷新页面。'
    return
  }
  scopeOpen.value = false
  const request = ++requestSequence
  result.value = null
  inspectShow.value = false
  detailOpen.value = false
  archived.value = false
  readingSnapshot.value = Boolean(snapshotId)

  inputError.value = null
  errorText.value = null
  keyword.value = value
  lastRequested.value = value
  loading.value = true
  // 新一轮查询：上一次的筛选 / 折叠状态不能带过来
  missingOpen.value = false
  unrelatedOnly.value = false
  startTimer()

  try {
    const response = snapshotId ? await entityApi.snapshot(snapshotId) : await entityApi.lookup(value, categories.value)
    if (request !== requestSequence) return
    if (!response || response.ok === false) {
      result.value = null
      errorText.value = '本次没有可用结果，请核对输入。'
      return
    }
    result.value = response
    keyword.value = response.query
    if (snapshotId) categories.value = response.filtered_categories ?? []
    archived.value = Boolean(snapshotId)
    if (!snapshotId) {
      // 刷新时回放刚才的报告。未开启历史的用户只在当前页保留结果。
      const query = response.history_id == null ? {} : { snapshot: String(response.history_id) }
      void router.replace({ name: 'entity-lookup', query })
      void loadHistory()
    }
  } catch (cause) {
    if (request !== requestSequence) return
    result.value = null
    errorText.value = snapshotId ? '无法读取该快照，可能已删除或只保存了摘要。未发起新查询。' : lookupErrorText(cause)
  } finally {
    if (request === requestSequence) {
      stopTimer()
      loading.value = false
      readingSnapshot.value = false
    }
  }
}

function submit(): void {
  if (!loading.value) void runLookup(keyword.value)
}

async function copySummary(): Promise<void> {
  if (!result.value) {
    message.warning('还没有可复制的查询结果')
    return
  }
  const ok = await copyText(summaryText(result.value))
  if (ok) message.success('已复制摘要（纯文本）')
  else message.error('复制失败，请手动拖选复制')
}

/** 只导出当前快照。筛选控制屏幕视图，所有导出保留完整记录。 */
function exportHtml(): void {
  if (!result.value) return
  try {
    downloadHtmlReport(result.value)
    message.success('已导出离线报告，分享前请核对主体和证号。')
  } catch {
    message.error('无法生成离线网页，请尝试导出 Markdown。')
  }
}

function exportMarkdown(): void {
  if (!result.value) return
  const report = result.value
  const content = report.markdown?.trim() ? report.markdown : fallbackMarkdown(report)
  downloadText(markdownFilename(report), content, 'text/markdown;charset=utf-8')
  message.success('已导出本次报告')
}

/**
 * 打印 / 另存 PDF。
 *
 * 为什么这条路径是「交给领导」的主力：它渲染的就是页面本身（实体卡、口径覆盖、
 * 分机构表、非精确匹配标注、未查询、未取到全都在），不依赖后端 Markdown 的
 * 章节取舍；`@media print` 保证白底、隐藏侧栏与按钮、表格不截断、页眉带标题与
 * 生成时间。`document.title` 会在打印期间换成报告名，Chrome「另存为 PDF」
 * 默认文件名就是它。
 */
async function printReport(): Promise<void> {
  if (!result.value) {
    message.warning('还没有可打印的查询结果')
    return
  }
  // 纸面上要完整信息：打印期间强制展开「未取到」；打印结束恢复用户原来的折叠状态
  const previousMissingOpen = missingOpen.value
  missingOpen.value = true
  printing.value = true
  const previousTitle = document.title
  document.title = reportDocumentTitle(result.value)
  await nextTick()
  const restore = (): void => {
    document.title = previousTitle
    printing.value = false
    missingOpen.value = previousMissingOpen
    window.removeEventListener('afterprint', restore)
  }
  window.addEventListener('afterprint', restore)
  try {
    window.print()
  } catch {
    restore()
  } finally {
    // 个别 webview 不派发 afterprint：兜底恢复标题，避免顶栏一直显示报告名
    window.setTimeout(() => {
      if (document.title !== previousTitle) restore()
    }, 2000)
  }
}

async function openInspect(row: IcpRowView): Promise<void> {
  inspectRecord.value = row.raw
  inspectShow.value = true
  evidenceNote.value = ''
  const report = result.value
  if (!archived.value || report?.history_id == null) return
  const channel = report.channels.find(item => item.records.includes(row.raw))
  if (!channel) return
  evidenceNote.value = '正在读取本地证据…'
  try {
    const fields = await entityApi.evidence(report.history_id, channel.channel_id, channel.records.indexOf(row.raw))
    if (inspectRecord.value !== row.raw || result.value !== report) return
    inspectRecord.value = { ...row.raw, payload: fields.payload, observation_id: fields.observation_id,
      channel_sha256: fields.channel_sha256 }
    evidenceNote.value = '已校验本地证据文件，以下包含当时提取的字段。'
  } catch {
    if (inspectRecord.value === row.raw) evidenceNote.value = '本地证据不可用或已清理，仅显示快照字段。'
  }
}

function toggleUnrelatedFilter(): void {
  unrelatedOnly.value = !unrelatedOnly.value
}

function onPrintMediaChange(event: MediaQueryListEvent): void {
  printing.value = event.matches
}

// 快照优先，带 value 的旧分享链接只预填，避免打开链接就请求外部来源。
watch(() => [route.name, route.query.snapshot, route.query.value] as const, ([name, id, value]) => {
  if (name !== 'entity-lookup') return
  if (typeof id === 'string' && id) {
    if (String(result.value?.history_id) !== id || result.value?.history_id == null) {
      void runLookup('', id)
    }
  } else if (typeof value === 'string' && value.trim()) {
    requestSequence++
    stopTimer()
    result.value = null
    errorText.value = null
    loading.value = false
    keyword.value = value.trim()
    void router.replace({ name, query: { ...route.query, value: undefined } })
    message.info('已从链接填入查询词。确认查询范围后再提交。')
  } else if (result.value?.history_id != null || loading.value) {
    requestSequence++
    stopTimer()
    result.value = null
    keyword.value = ''
    loading.value = false
  } else {
    errorText.value = null
  }
}, { immediate: true })

onMounted(() => {
  void institutions.load()
  void schema.ensureLoaded()
  void loadHistory()
  // 打印态由媒体查询驱动：Ctrl+P 与 Playwright 的 emulate_media('print') 都能命中
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    printMedia = window.matchMedia('print')
    printing.value = printMedia.matches
    printMedia.addEventListener?.('change', onPrintMediaChange)
  }
})

onBeforeUnmount(() => {
  requestSequence++
  stopTimer()
  printMedia?.removeEventListener?.('change', onPrintMediaChange)
  printMedia = null
})
</script>

<template>
  <div class="qq-page qq-entity-page">
    <!-- 只在打印时出现：打印稿的页眉（标题 + 生成时间 + 口径说明） -->
    <div v-if="result" class="qq-print-head">
      <h1>资质报告 · {{ entityTitle(result) }}</h1>
      <p class="qq-print-head-meta">
        <template v-if="result.query">查询词 {{ result.query }} · </template>
        生成于 {{ formatDateTime(result.generated_at) }} · {{ coverageText(result) }}
      </p>
      <p class="qq-print-head-note">
        数据来自各政府网站的公开发布内容，非官方接口；以源站为准。标注「主体待核」的行请核对主体名。
      </p>
    </div>

    <page-header
      title="一键全查"
      subtitle="输入公司全称、域名或统一社会信用代码，查看资质记录、状态依据与来源。"
      class="qq-print-hide"
    >
      <template v-if="result" #actions>
        <n-button size="small" quaternary :disabled="!result" @click="copySummary">
          <template #icon>
            <app-icon :icon="CopyOutline" :size="14" />
          </template>
          复制摘要
        </n-button>
        <n-button size="small" secondary type="primary" title="包含主体和证号，可断网阅读，不包含原始响应" @click="exportHtml">
          <template #icon>
            <app-icon :icon="DownloadOutline" :size="14" />
          </template>
          导出离线网页
        </n-button>
        <n-button size="small" secondary :disabled="!result" @click="exportMarkdown">
          <template #icon>
            <app-icon :icon="DownloadOutline" :size="14" />
          </template>
          导出 Markdown
        </n-button>
        <n-button size="small" type="primary" :disabled="!result" @click="printReport">
          <template #icon>
            <app-icon :icon="PrintOutline" :size="14" />
          </template>
          打印 / 另存 PDF
        </n-button>
      </template>
    </page-header>

    <!-- 一个大输入框 + 一个按钮：主入口不做任何二选一的岔路 -->
    <section class="qq-lookup qq-print-hide" aria-label="一键全查输入">
      <div class="qq-lookup-row">
        <n-input
          v-model:value="keyword"
          :disabled="loading"
          size="large"
          placeholder="公司名称 / 域名 / 统一社会信用代码"
          clearable
          :input-props="{ autocomplete: 'off', 'aria-label': '公司名称 / 域名 / 统一社会信用代码' }"
          @keyup.enter="submit"
        />
        <n-button type="primary" size="large" :loading="loading" class="qq-lookup-submit" @click="submit">
          <template #icon>
            <app-icon :icon="SearchOutline" :size="16" />
          </template>
          {{ categories.length ? '查询' : '全查' }}
        </n-button>
      </div>
      <div v-if="Object.keys(catalog).length || categories.length" class="qq-scope">
        <button type="button" class="qq-scope-toggle" aria-controls="query-scope" :aria-expanded="scopeOpen"
          :disabled="loading" @click="scopeOpen = !scopeOpen">
          <app-icon :icon="FunnelOutline" :size="14" />
          <span>查询范围 · {{ scopeLabel }}</span>
          <span>{{ scopeOpen ? '收起' : '调整' }}</span>
        </button>
        <button v-if="categories.length" type="button" class="qq-scope-reset" :disabled="loading" @click="categories = []">恢复全查</button>
      </div>
      <div v-show="scopeOpen" id="query-scope" role="group" aria-label="选择资质类别">
        <button v-for="(label, id) in catalog" :key="id" type="button" :aria-pressed="categories.includes(id)"
          :disabled="loading" @click="toggleCategory(id)">
          <span aria-hidden="true">{{ categories.includes(id) ? '✓' : '+' }}</span> {{ label }}
        </button>
      </div>
      <p class="qq-lookup-hint" aria-live="polite">
        <app-icon :icon="SparklesOutline" :size="12" tone="accent" />
        <span v-if="preview">
          {{ keyword.trim() ? targetKindLabel(inputKind) : '按企业名称' }} · 预计查询 {{ preview.planned }} 个任务
          <template v-if="preview.requires_resolution"> · 需先从 ICP 备案确定主办单位</template>
        </span>
        <span v-else>{{ planError ? '查询计划暂不可用，实际覆盖见报告。' : '正在预览查询计划…' }}</span>
      </p>
      <details v-if="preview && (preview.tasks?.length || preview.skipped.length)" class="qq-plan-details">
        <summary>查看机构与来源<span v-if="preview.skipped.length"> · 预计跳过 {{ preview.skipped.length }} 项</span></summary>
        <div v-for="task in preview.tasks" :key="task.institution + task.channel">
          {{ task.institution }} · {{ task.channel }} · {{ task.source }}
        </div>
        <strong v-if="preview.skipped.length">预计跳过</strong>
        <div v-for="item in preview.skipped" :key="item.institution + item.channel">
          {{ item.institution }} · {{ item.channel }} · {{ humanizeSkipReason(item.reason) }}
        </div>
      </details>
      <p v-if="keyword.trim() && !loading && (!result || result.query !== keyword.trim())" class="qq-small qq-muted" style="margin: 0">
        提交后会向适用来源发送检索词。只想体验流程时，可打开离线示例。
      </p>
      <div class="qq-lookup-samples">
        <span class="qq-small qq-soft">填入示例</span>
        <button
          v-for="sample in SAMPLES"
          :key="sample"
          type="button"
          class="qq-sample-chip"
          :disabled="loading"
          @click="keyword = sample"
        >
          {{ sample }}
        </button>
        <!-- 历史复用：结果页也留一条回跳路径，不用滚回空态才能再查 -->
        <template v-if="historyItems.length">
          <span class="qq-lookup-divider" aria-hidden="true" />
          <span class="qq-small qq-soft qq-lookup-recent">
            <app-icon :icon="TimeOutline" :size="11" />
            最近
          </span>
          <button
            v-for="item in historyItems.slice(0, 3)"
            :key="`chip-${String(item.id)}`"
            type="button"
            class="qq-sample-chip is-history"
            :title="`${item.keyword} · ${item.result_count} 条 · ${formatRelative(item.created_at)}`"
            :disabled="loading"
            @click="openHistory(item)"
          >
            {{ item.keyword }}
          </button>
        </template>
      </div>
    </section>

    <n-alert v-if="inputError" type="warning" :show-icon="true" closable class="qq-print-hide" @close="inputError = null">
      {{ inputError }}
    </n-alert>

    <n-alert v-if="errorText" type="error" :show-icon="true" class="qq-print-hide">
      <div class="qq-row" style="justify-content: space-between; gap: 12px">
        <span>{{ errorText }}</span>
        <n-button v-if="route.query.snapshot && !lastRequested" size="tiny" @click="router.push({ name: 'history' })">查看历史</n-button>
        <n-button v-else size="tiny" @click="submit">重试</n-button>
      </div>
    </n-alert>

    <n-alert v-if="loading && readingSnapshot" type="info">正在读取历史快照…</n-alert>
    <entity-progress
      v-else-if="loading"
      :keyword="lastRequested"
      :elapsed-ms="loadingElapsedMs"
      :planned="preview?.planned"
    />

    <template v-else-if="result">
      <n-alert v-if="archived" type="info">历史快照 · {{ formatDateTime(result.generated_at) }}。本页显示当时保存的规范化记录，未重新查询。</n-alert>
      <n-alert v-if="result.history_error" type="warning">{{ result.history_error }}，建议立即导出。</n-alert>
      <entity-card :result="result" @detail="detailOpen = true" />
      <entity-snapshot v-if="detailOpen" :result="result" @close="detailOpen = false" @inspect="openInspect" />

      <!-- 筛选提示：从概览点「只看这些行」后，页面只保留非精确匹配的记录 -->
      <div v-if="unrelatedOnly" class="qq-filter-banner qq-print-hide">
        <app-icon :icon="FunnelOutline" :size="13" tone="accent" />
        <span>仅显示 {{ overview.unrelatedCount }} 条主体待核记录，复制、导出和打印保留全部记录。</span>
        <button type="button" @click="unrelatedOnly = false">显示全部记录</button>
      </div>

      <div class="qq-entity-layout">
        <div class="qq-entity-main">
          <!-- 零结果：一张总结卡代替十几张一模一样的「负证据」卡 -->
          <entity-zero-result
            v-if="isZeroResult"
            :subject="entityTitle(result)"
            :query="result.query || keyword"
            :coverage="coverage"
            :negative-count="overview.negative"
            :missing-open="missingExpanded"
            @toggle-missing="missingOpen = !missingOpen"
          />

          <entity-group-table
            v-for="group in visibleGroups"
            :key="group.key"
            :group="group"
            :subject="entityTitle(result)"
            :print-all="printing"
            :only-unrelated="unrelatedOnly && !printing"
            @inspect="openInspect"
          />

          <!-- 本次未查询：按设计没跑的口径，必须显式告诉用户（尤其是营业执照/信用信息这类） -->
          <entity-skipped-list v-if="skips.length" :items="skips" :coverage="coverage" />

          <entity-missing-list
            v-if="missing.length"
            :items="missing"
            :collapsible="isZeroResult"
            :open="missingExpanded"
            @update:open="missingOpen = $event"
            @retry="retryReport"
          />

          <n-card v-if="!hasAnyChannel && !skips.length" size="small">
            <empty-state description="后端没有返回任何口径：检查一下数据源是否已接入" />
          </n-card>
          <n-card v-else-if="!groups.length && !missing.length && !isZeroResult" size="small">
            <empty-state description="所有口径都返回了记录，但都被过滤掉了" />
          </n-card>
        </div>

        <aside class="qq-entity-aside" aria-label="结果概览">
          <entity-overview :result="result" :unrelated-only="unrelatedOnly && !printing" @toggle-unrelated="toggleUnrelatedFilter" />
        </aside>
      </div>
    </template>

    <template v-else>
      <n-card size="small" class="qq-entity-blank qq-print-hide">
        <div class="qq-demo-entry">
          <div>
            <h2>先看一份示例报告</h2>
            <p>从一个域名查看资质依据、待核主体和状态冲突。使用虚构数据，无需联网查询。</p>
          </div>
          <n-button secondary type="primary" @click="router.push({ name: 'demo', query: { demo: '1' } })">
            打开离线示例
            <template #icon><app-icon :icon="ArrowForwardOutline" :size="15" /></template>
          </n-button>
        </div>
        <ul class="qq-entity-blank-list">
          <li>
            <b>域名</b>
            <span>先定位网站备案中的主办单位，再按企业名称查询。</span>
          </li>
          <li>
            <b>企业名称</b>
            <span>用全称命中率最高；简称可能解析不到主体。</span>
          </li>
          <li>
            <b>统一社会信用代码</b>
            <span>输入 18 位信用代码，可查仅接受代码的来源。</span>
          </li>
        </ul>
      </n-card>

      <n-card v-if="historyItems.length" size="small" class="qq-entity-history qq-print-hide">
        <div class="qq-entity-history-head">
          <app-icon :icon="TimeOutline" :size="14" tone="soft" />
          <h3>最近查询</h3>
          <span class="qq-small qq-soft">点击查看当时的快照，旧记录只回填查询词。</span>
        </div>
        <div class="qq-entity-history-list">
          <button
            v-for="item in historyItems.slice(0, 6)"
            :key="String(item.id)"
            type="button"
            class="qq-entity-history-item"
            :title="`${item.keyword} · ${formatRelative(item.created_at)} · ${item.result_count} 条`"
            @click="openHistory(item)"
          >
            <span class="qq-entity-history-key">{{ item.keyword }}</span>
            <span class="qq-small qq-soft">{{ hasSnapshot(item) ? '快照' : '仅摘要' }} · {{ item.result_count }} 条 · {{ formatRelative(item.created_at) }}</span>
            <app-icon :icon="ArrowForwardOutline" :size="13" tone="soft" />
          </button>
        </div>
      </n-card>
    </template>

    <evidence-drawer v-model:show="inspectShow" :record="inspectRecord" :note="evidenceNote" />
  </div>
</template>

<style scoped>
.qq-demo-entry { display: flex; justify-content: space-between; align-items: center; gap: 14px; padding: 10px; flex-wrap: wrap; }
.qq-demo-entry h2 { font-size: 17px; margin: 0; }
.qq-demo-entry p { margin: 6px 0 0; color: var(--qq-text-dim); font-size: 13px; }
.qq-entity-page {
  gap: 18px;
}

/* ---------------- 输入 ---------------- */

.qq-lookup {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px 18px 16px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius);
  background: var(--qq-surface);
  box-shadow: var(--qq-shadow);
}

.qq-lookup-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.qq-lookup-row :deep(.n-input) {
  flex: 1;
  min-width: 0;
}

.qq-lookup-submit {
  flex: none;
  min-width: 104px;
}

.qq-lookup-hint {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--qq-text-soft);
}

.qq-scope, .qq-scope-toggle { display: flex; align-items: center; gap: 8px; }
.qq-scope { flex-wrap: wrap; }
.qq-scope button, #query-scope button {
  font: inherit; font-size: 13px; background: none; border: 0; padding: 3px 0;
  cursor: pointer; color: var(--qq-primary); text-align: left;
}
.qq-scope-toggle span:first-of-type { color: var(--qq-text); }
.qq-scope-toggle span:last-child, .qq-scope .qq-scope-reset { font-size: 12px; flex: none; }
#query-scope {
  display: grid; gap: 6px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  padding: 4px 0 8px;
}
#query-scope button {
  color: var(--qq-text-dim); padding: 8px; border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm); font-size: 12px;
}
#query-scope button span { display: inline-block; width: 14px; color: var(--qq-primary); }
#query-scope button:hover, #query-scope button[aria-pressed=true] {
  background: var(--qq-primary-softer); border-color: var(--qq-primary); color: var(--qq-text);
}
.qq-plan-details { font-size: 12px; line-height: 1.8; color: var(--qq-text-dim); }
.qq-plan-details summary { cursor: pointer; color: var(--qq-primary); }
.qq-lookup-samples {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 2px;
}

.qq-lookup-divider {
  width: 1px;
  height: 12px;
  margin: 0 4px;
  background: var(--qq-border);
}

.qq-lookup-recent {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.qq-sample-chip.is-history {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
  background: var(--qq-primary-softer);
}

.qq-sample-chip {
  border: 1px solid var(--qq-border);
  background: var(--qq-surface-2);
  color: var(--qq-text-dim);
  font: inherit;
  font-size: 11.5px;
  line-height: 1.7;
  padding: 1px 9px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.15s ease;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.qq-sample-chip:hover {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
  background: var(--qq-primary-softer);
}

/* ---------------- 筛选提示 ---------------- */

.qq-filter-banner {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border: 1px solid var(--qq-accent-edge);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-accent-soft);
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.qq-filter-banner button {
  margin-left: auto;
  border: none;
  background: transparent;
  color: var(--qq-accent);
  font: inherit;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}

.qq-filter-banner button:hover {
  text-decoration: underline;
}

/* ---------------- 结果布局：主列 + 右栏概览 ---------------- */

.qq-entity-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

@media (min-width: 1000px) {
  .qq-entity-layout {
    grid-template-columns: minmax(0, 1fr) 290px;
  }

  .qq-entity-aside {
    position: sticky;
    /* 顶栏 58px + 一点呼吸：滚动结果时概览一直贴在上面 */
    top: 8px;
  }
}

.qq-entity-main {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.qq-entity-aside {
  min-width: 0;
}

/* ---------------- 空态 / 历史 ---------------- */

.qq-entity-blank-list {
  list-style: none;
  margin: 0;
  padding: 14px 0 0;
  border-top: 1px dashed var(--qq-border);
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px 24px;
}

.qq-entity-blank-list li {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--qq-text-soft);
}

.qq-entity-blank-list b {
  font-size: 12.5px;
  color: var(--qq-text);
  font-weight: 600;
}

.qq-entity-history-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.qq-entity-history-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.qq-entity-history-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.qq-entity-history-item {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
  max-width: 100%;
  padding: 6px 12px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  color: var(--qq-text);
  font: inherit;
  cursor: pointer;
  text-align: left;
  transition: all 0.16s ease;
}

.qq-entity-history-item:hover {
  border-color: var(--qq-primary-edge);
  background: var(--qq-primary-softer);
}

.qq-entity-history-key {
  font-size: 12.5px;
  font-weight: 600;
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 1000px) {
  .qq-lookup-row {
    flex-wrap: wrap;
  }

  .qq-lookup-submit {
    width: 100%;
  }
}

/* ---------------- 打印稿页眉 ---------------- */

.qq-print-head {
  display: none;
}

/* ==================================================================
   打印 / 另存 PDF
   - 白底 + 浅色令牌（深色主题下也强制走浅色，纸面才看得清）
   - 隐藏侧栏、顶栏、输入区、按钮、历史卡
   - 表格不截断：横向滚动容器展开、单元格允许换行
   - 页眉带标题与生成时间
   ================================================================== */
@media print {
  /* 深色主题的 CSS 变量写在 <html> 的行内样式上，必须 !important 才能盖住 */
  :global(html) {
    --qq-scheme: light;
    --qq-bg: #ffffff !important;
    --qq-surface: #ffffff !important;
    --qq-surface-2: #f4f6f8 !important;
    --qq-border: #d6dde2 !important;
    --qq-border-strong: #b9c4cb !important;
    --qq-text: #16202a !important;
    --qq-text-dim: #33434f !important;
    --qq-text-soft: #55636d !important;
    --qq-primary: #21536d !important;
    --qq-primary-hover: #21536d !important;
    --qq-primary-pressed: #21536d !important;
    --qq-primary-soft: #e8f0f4 !important;
    --qq-primary-softer: #f3f8fa !important;
    --qq-primary-edge: #9dbecd !important;
    --qq-accent: #7a5320 !important;
    --qq-accent-soft: #faf3e6 !important;
    --qq-accent-edge: #cba875 !important;
    --qq-info: #21536d !important;
    --qq-success: #1f5c43 !important;
    --qq-warning: #6f4a10 !important;
    --qq-danger: #8f2f27 !important;
    --qq-shadow: none !important;
    --qq-shadow-lift: none !important;
    background: #ffffff !important;
  }

  :global(body) {
    background: #ffffff !important;
  }

  :global(.qq-bg-layer) {
    display: none !important;
  }

  /* 侧栏 / 顶栏 / 滚动容器：全部让位给纸面 */
  :global(.qq-sider),
  :global(.qq-header) {
    display: none !important;
  }

  :global(.qq-shell),
  :global(.qq-main-layout),
  :global(.qq-content) {
    height: auto !important;
    overflow: visible !important;
    background: #ffffff !important;
  }

  :global(.n-layout),
  :global(.n-layout-content),
  :global(.n-card) {
    background: #ffffff !important;
    box-shadow: none !important;
  }

  .qq-entity-page {
    gap: 10px;
  }

  .qq-print-head {
    display: block !important;
    padding-bottom: 8px;
    margin-bottom: 4px;
    border-bottom: 2px solid #21536d;
  }

  .qq-print-head h1 {
    margin: 0;
    font-size: 17pt;
    letter-spacing: -0.01em;
    color: #16202a;
  }

  .qq-print-head-meta {
    margin: 4px 0 0;
    font-size: 9.5pt;
    line-height: 1.5;
    color: #33434f;
  }

  .qq-print-head-note {
    margin: 3px 0 0;
    font-size: 8.5pt;
    line-height: 1.5;
    color: #55636d;
  }

  /* 屏幕上该隐藏的东西：输入区、按钮、历史、空白态 */
  .qq-print-hide {
    display: none !important;
  }

  :global(.n-button),
  :global(.n-pagination),
  :global(.qq-table-toolbar),
  :global(.qq-table-foot),
  :global(.qq-table-note) {
    display: none !important;
  }

  /* 纸质单列：概览排在正文后面，避免挤成两栏 */
  .qq-entity-layout {
    display: block !important;
  }

  .qq-entity-aside {
    position: static !important;
    margin-top: 10px;
  }

  .qq-entity-main {
    gap: 10px;
  }

  :global(.n-card) {
    border: 1px solid #d6dde2 !important;
    border-radius: 4px !important;
    break-inside: avoid;
    page-break-inside: avoid;
  }

  /* 表格不截断：滚动容器摊平、单元格允许折行、省略号失效 */
  :global(.qq-table-scroll) {
    overflow: visible !important;
    max-height: none !important;
  }

  :global(.qq-table) {
    width: 100% !important;
    min-width: 0 !important;
    table-layout: auto !important;
    font-size: 9pt !important;
  }

  :global(.qq-table th),
  :global(.qq-table td) {
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
    word-break: break-word;
  }

  :global(.n-ellipsis),
  :global(.n-ellipsis__text) {
    display: block !important;
    max-width: none !important;
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
  }

  /* 操作列（查看全部字段）在纸上没有意义 */
  :global(.qq-th-actions),
  :global(.qq-td-actions) {
    display: none !important;
  }

  /* 只对屏幕有意义的交互件：折叠开关、跳转按钮、筛选按钮 */
  :deep(.qq-missing-toggle),
  :deep(.qq-skip-link),
  :deep(.qq-skip-foot-link),
  :deep(.qq-skip-foot),
  :deep(.qq-overview-unrelated-btn),
  :deep(.qq-filter-banner) {
    display: none !important;
  }

  /* 标签统一成浅灰，避免深色主题的底色把字吃掉 */
  :global(.n-tag) {
    background: #eef2f4 !important;
    color: #33434f !important;
    border-color: #d6dde2 !important;
  }

  :global(.qq-table thead th) {
    background: #eef2f4 !important;
    color: #33434f !important;
  }
}
</style>
