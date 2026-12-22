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
import { entityApi } from '@/components/entity/entityClient'
import EntityCard from '@/components/entity/EntityCard.vue'
import EntityGroupTable from '@/components/entity/EntityGroupTable.vue'
import EntityMissingList from '@/components/entity/EntityMissingList.vue'
import EntityOverview from '@/components/entity/EntityOverview.vue'
import EntityProgress from '@/components/entity/EntityProgress.vue'
import EntitySkippedList from '@/components/entity/EntitySkippedList.vue'
import EntityZeroResult from '@/components/entity/EntityZeroResult.vue'
import { buildCoverage, buildGroups, buildMissing, buildOverview } from '@/components/entity/grouping'
import { buildSkips } from '@/components/entity/skips'
import {
  coverageText,
  entityTitle,
  fallbackMarkdown,
  markdownFilename,
  prepareMarkdownForDownload,
  reportDocumentTitle,
  summaryText,
} from '@/components/entity/text'
import { useInstitutionsStore } from '@/stores/institutions'
import { useSchemaStore } from '@/stores/schema'
import { formatDateTime, formatRelative } from '@/utils/datetime'
import { downloadText } from '@/utils/export'
import { copyText } from '@/utils/format'
import type { IcpRowView } from '@/utils/icp'

/**
 * `/entity` 一键全查 —— 产品主入口。
 *
 * 与「机构速查」的分工：
 * - 机构速查是**先选机构、再查一条**（用户已经知道该找谁）；
 * - 一键全查是**只给一个名字**，后端并行打完所有已接入口径，按机构分组返回。
 *
 * 改这个页面时别破坏这几条：
 * 1. `POST /api/entity` 是同步聚合接口，没有流式事件 —— 查询中只给「预计最多 N 个口径 +
 *    正在跑的机构 + 已等待时长」，**不显示「已完成 0/N」这种永远不动的假进度**；
 * 2. 数字只有一个来源：后端 `summary` + `channels` + `skipped`（见 grouping.buildCoverage）。
 *    口径总数 = channels.length + skipped.length；页头「数据源」是适配器数（/api/sources），
 *    两者不是一回事，本页不做换算；
 * 3. 单个口径失败不影响整份结果，失败的口径进「未取到」；「应答但无记录」是负证据，
 *    和失败分开统计；`skipped` 是**按设计没查**，单独一块并给去机构速查的链接；
 * 4. 列定义永远来自 `/api/schema`（ResultTable 负责），本页不硬编码任何列。
 */
const route = useRoute()
const router = useRouter()
const message = useMessage()
const institutions = useInstitutionsStore()
const schema = useSchemaStore()

/** 示例值：三个输入形态各给一个，用户一眼就知道这个框吃哪种输入 */
const SAMPLES = ['腾讯', 'baidu.com', '91500107663584502W'] as const

const keyword = ref('')
const loading = ref(false)
const loadingElapsedMs = ref(0)
const result = ref<EntityLookupResponse | null>(null)
const errorText = ref<string | null>(null)
const inputError = ref<string | null>(null)
const exporting = ref(false)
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
  unrelatedOnly.value ? groups.value.filter((group) => group.unrelatedCount > 0) : groups.value,
)

const missingExpanded = computed(() => missingOpen.value || printing.value)

/**
 * 查询中「正在跑哪些机构」：来自机构目录（`/api/institutions`）的可用口径。
 * 目录没加载出来时，进度卡会退化成一句「正在并行查询各监管口径」，不编数字。
 */
const progressTargets = computed(() =>
  institutions.availableItems
    .map((institution) => ({
      id: institution.id,
      label: institution.label,
      channels: (institution.channels ?? []).filter((channel) => channel.available).length,
    }))
    .filter((item) => item.channels > 0),
)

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

/** 把查询词写进地址栏：刷新 / 分享 / 从历史回跳都能复现同一份结果 */
function syncRoute(value: string): void {
  const current = typeof route.query.value === 'string' ? route.query.value : ''
  if (current === value) return
  void router.replace({ name: 'entity-lookup', query: { value } })
}

async function loadHistory(): Promise<void> {
  try {
    const response = await historyApi.list({ type: 'entity', limit: 6 })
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
  if (!(cause instanceof ApiError)) return '查询失败：无法连接后端或后端未实现 POST /api/entity'
  if (cause.code === 404 || cause.code === 405) {
    return `后端还没有实现 POST /api/entity（HTTP ${cause.code}）。前端已按契约实现，接口上线后无需改动。`
  }
  if (cause.code === 0 || cause.code === -1) return `查询失败：${cause.message}`
  return cause.message
}

/**
 * 跑一次全查。
 *
 * 空输入不走请求（后端一定会 400）；失败时清空旧结果，避免用户把上一次的
 * 结果当成这一次的。
 */
async function runLookup(raw: string): Promise<void> {
  const value = String(raw ?? '').trim()
  if (!value) {
    inputError.value = '请先输入公司名称、域名或统一社会信用代码'
    return
  }
  if (loading.value) return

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
    const response = await entityApi.lookup(value)
    if (!response || response.ok === false) {
      result.value = null
      errorText.value = '本次查询没有可用的聚合结果（后端返回 ok=false），请换个写法再试。'
      return
    }
    result.value = response
    syncRoute(value)
    void loadHistory()
  } catch (cause) {
    result.value = null
    errorText.value = lookupErrorText(cause)
  } finally {
    stopTimer()
    loading.value = false
  }
}

function submit(): void {
  void runLookup(keyword.value)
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

/**
 * 导出 Markdown：调 `GET /api/entity?...&format=md` 拿服务端原文，前端只负责下载。
 *
 * - 下载前只做**展示型**修正：UTC 时间戳转本地时间、状态码翻中文（见 text.ts），
 *   章节结构与数字一律不动；
 * - 后端 404 / 405（端点没上线 / 部署的是旧版本）时才用本地兜底，兜底结构对齐页面；
 * - 文件名全中文 `资质全查-腾讯-2026-12-22-0003.md`，Windows 双击可打开。
 */
async function exportMarkdown(): Promise<void> {
  if (!result.value) {
    message.warning('还没有可导出的查询结果')
    return
  }
  exporting.value = true
  const filename = markdownFilename(result.value)
  try {
    const text = await entityApi.markdown(result.value.query || keyword.value)
    const raw = typeof text === 'string' ? text : ''
    const content = prepareMarkdownForDownload(raw)
    if (!content.trim()) throw new ApiError(-1, '后端没有返回 Markdown 内容')
    downloadText(filename, content, 'text/markdown;charset=utf-8')
    message.success('已导出 Markdown（内容由服务端 /api/entity?format=md 生成）')
  } catch (cause) {
    const reason = cause instanceof ApiError ? cause.message : '接口不可用'
    const notImplemented = cause instanceof ApiError && (cause.code === 404 || cause.code === 405)
    // 契约：Markdown 由后端给；只有端点不存在（404/405）时才用本地兜底
    if (notImplemented) {
      if (result.value) {
        downloadText(filename, fallbackMarkdown(result.value), 'text/markdown;charset=utf-8')
        message.warning(`服务端 Markdown 不在线（${reason}），已导出本地兜底版本（结构对齐页面）`)
      } else {
        message.error(`导出失败：${reason}`)
      }
      return
    }
    message.error(`导出失败：${reason}。可以改用右上角「打印 / 另存 PDF」出报告。`)
  } finally {
    exporting.value = false
  }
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

function openInspect(row: IcpRowView): void {
  inspectRecord.value = row.raw
  inspectShow.value = true
}

function toggleUnrelatedFilter(): void {
  unrelatedOnly.value = !unrelatedOnly.value
}

function onPrintMediaChange(event: MediaQueryListEvent): void {
  printing.value = event.matches
}

// 地址栏带 value 时自动查一次（刷新 / 分享 / 浏览器回退都能复现）
watch(
  () => route.query.value,
  (value) => {
    const next = typeof value === 'string' ? value.trim() : ''
    if (!next || next === lastRequested.value) return
    void runLookup(next)
  },
)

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
  const initial = typeof route.query.value === 'string' ? route.query.value : ''
  if (initial.trim()) void runLookup(initial)
})

onBeforeUnmount(() => {
  stopTimer()
  printMedia?.removeEventListener?.('change', onPrintMediaChange)
  printMedia = null
})
</script>

<template>
  <div class="qq-page qq-entity-page">
    <!-- 只在打印时出现：打印稿的页眉（标题 + 生成时间 + 口径口径说明） -->
    <div v-if="result" class="qq-print-head">
      <h1>资质全查报告 · {{ entityTitle(result) }}</h1>
      <p class="qq-print-head-meta">
        <template v-if="result.query">查询词 {{ result.query }} · </template>
        生成于 {{ formatDateTime(result.generated_at) }} · {{ coverageText(result) }}
      </p>
      <p class="qq-print-head-note">
        数据来自各政府网站的公开发布内容，非官方接口；以源站为准。标注「非精确匹配」的行请核对主体名。
      </p>
    </div>

    <page-header
      title="一键全查"
      subtitle="给一个名字，把各监管口径一次查完：域名先解析主办单位，企业名和统一社会信用代码按主体直接查。"
      class="qq-print-hide"
    >
      <template #actions>
        <n-button size="small" quaternary :disabled="!result" @click="copySummary">
          <template #icon>
            <app-icon :icon="CopyOutline" :size="14" />
          </template>
          复制摘要
        </n-button>
        <n-button size="small" secondary :disabled="!result" :loading="exporting" @click="exportMarkdown">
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
          全查
        </n-button>
      </div>
      <p class="qq-lookup-hint">
        <app-icon :icon="SparklesOutline" :size="12" tone="accent" />
        输入域名会先解析主办单位，再查它的全部资质。
      </p>
      <div class="qq-lookup-samples">
        <span class="qq-small qq-soft">示例</span>
        <button
          v-for="sample in SAMPLES"
          :key="sample"
          type="button"
          class="qq-sample-chip"
          @click="runLookup(sample)"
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
            @click="runLookup(item.keyword)"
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
        <n-button size="tiny" @click="submit">重试</n-button>
      </div>
    </n-alert>

    <entity-progress
      v-if="loading"
      :keyword="keyword"
      :elapsed-ms="loadingElapsedMs"
      :targets="progressTargets"
    />

    <template v-else-if="result">
      <entity-card :result="result" />

      <!-- 筛选提示：从概览点「只看这些行」后，页面只保留非精确匹配的记录 -->
      <div v-if="unrelatedOnly" class="qq-filter-banner qq-print-hide">
        <app-icon :icon="FunnelOutline" :size="13" tone="accent" />
        <span>正在只看「可能不相关」的 {{ overview.unrelatedCount }} 条记录（未隐藏其它记录，只是筛选视图）</span>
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
            :only-unrelated="unrelatedOnly"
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
            @retry="submit"
          />

          <n-card v-if="!hasAnyChannel && !skips.length" size="small">
            <empty-state description="后端没有返回任何口径：检查一下数据源是否已接入" />
          </n-card>
          <n-card v-else-if="!groups.length && !missing.length && !isZeroResult" size="small">
            <empty-state description="所有口径都返回了记录，但都被过滤掉了" />
          </n-card>
        </div>

        <aside class="qq-entity-aside" aria-label="结果概览">
          <entity-overview :result="result" :unrelated-only="unrelatedOnly" @toggle-unrelated="toggleUnrelatedFilter" />
        </aside>
      </div>
    </template>

    <template v-else>
      <n-card size="small" class="qq-entity-blank qq-print-hide">
        <empty-state description="输入公司名称、域名或统一社会信用代码，一次查完各监管口径">
          <template #action>
            <n-button size="small" @click="runLookup(SAMPLES[1])">
              <template #icon>
                <app-icon :icon="SearchOutline" :size="14" />
              </template>
              先试一次 baidu.com
            </n-button>
          </template>
        </empty-state>
        <ul class="qq-entity-blank-list">
          <li>
            <b>域名</b>
            <span>先查网站备案拿到主办单位，再拿主办单位去打别的口径（这样域名和公司是对得上的）。</span>
          </li>
          <li>
            <b>企业名称</b>
            <span>用全称命中率最高；简称可能解析不到主体。</span>
          </li>
          <li>
            <b>统一社会信用代码</b>
            <span>18 位，最准；部分只认代码的旁路（如重庆信用中国）只有这种输入才查得到。</span>
          </li>
        </ul>
      </n-card>

      <n-card v-if="historyItems.length" size="small" class="qq-entity-history qq-print-hide">
        <div class="qq-entity-history-head">
          <app-icon :icon="TimeOutline" :size="14" tone="soft" />
          <h3>最近查询</h3>
          <span class="qq-small qq-soft">点一条直接重跑（来自 GET /api/history?type=entity）</span>
        </div>
        <div class="qq-entity-history-list">
          <button
            v-for="item in historyItems"
            :key="String(item.id)"
            type="button"
            class="qq-entity-history-item"
            :title="`${item.keyword} · ${formatRelative(item.created_at)} · ${item.result_count} 条`"
            @click="runLookup(item.keyword)"
          >
            <span class="qq-entity-history-key">{{ item.keyword }}</span>
            <span class="qq-small qq-soft">{{ item.result_count }} 条 · {{ formatRelative(item.created_at) }}</span>
            <app-icon :icon="ArrowForwardOutline" :size="13" tone="soft" />
          </button>
        </div>
      </n-card>
    </template>

    <evidence-drawer v-model:show="inspectShow" :record="inspectRecord" />
  </div>
</template>

<style scoped>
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
