/**
 * 「一键全查」结果的纯逻辑：分组 / 未取到 / 概览。
 *
 * 页面组件只做渲染，所有「哪条进表、哪条进未取到、数字怎么算」都在这里，
 * 这样同一份结果在页面、摘要文本、Markdown 之外的任何地方复用都只有一套口径。
 */
import type { EntityChannelResult, EntityLookupResponse, LicenseRecordWithRaw } from '@/api/types'
import { categoryMeta, sortCategories } from '@/utils/category'
import { toIcpRows, type IcpRowView } from '@/utils/icp'

/**
 * 「已核查、未列入名单」的状态码。
 *
 * 它是一条**否定性结论**（查过了、不在名单里），不是一条资质记录：
 * 后端 `summary.total_records` 也不计它。页面必须同样处理，否则
 * 「记录 85 条」和表格行数会自相矛盾。
 */
const NOT_LISTED = 'not_listed'

/** 一个口径的记录拆成两堆：真记录（进表格）与「未列入」结论（进负证据） */
function splitRecords(records: LicenseRecordWithRaw[] | null | undefined): {
  visible: LicenseRecordWithRaw[]
  notListed: number
} {
  const visible: LicenseRecordWithRaw[] = []
  let notListed = 0
  for (const record of records ?? []) {
    if (String(record.status ?? '') === NOT_LISTED) notListed += 1
    else visible.push(record)
  }
  return { visible, notListed }
}

/** 归一化后的口径错误：后端可能给对象，也可能给纯字符串 */
export interface ChannelError {
  kind: string
  message: string
}

export function normalizeChannelError(
  error: EntityChannelResult['error'] | string | null | undefined,
): ChannelError | null {
  if (!error) return null
  if (typeof error === 'string') {
    return error.trim() ? { kind: 'unknown', message: error.trim() } : null
  }
  const kind = typeof error.kind === 'string' && error.kind ? error.kind : 'unknown'
  const message = typeof error.message === 'string' && error.message ? error.message : '未返回错误详情'
  return { kind, message }
}

/** 一个「机构 + 口径」的展示视图 */
export interface EntityChannelView {
  key: string
  institutionId: string
  institution: string
  channelId: string
  channel: string
  sourceId: string | null
  /** 可见记录数（不含「未列入」结论） */
  recordsCount: number
  notice: string
  partial: boolean
  /** 「已核查、未列入名单」条数：结论，不是记录 */
  notListed: number
  /** 本口径里「可能不是同一家主体」的条数（后端 related=false） */
  unrelatedCount: number
  /** 源站应答是否成功 */
  ok: boolean
  /** 负证据：源站应答成功，但一条可见记录都没有 */
  negative: boolean
  elapsedMs: number | null
  rows: EntityRowView[]
  error: ChannelError | null
}

/**
 * 一行记录 + 主体匹配标记。
 *
 * `related === false` 表示主体归属待核。
 * 这类行**不隐藏**（上游确实返回了），但必须显著标注「非精确匹配」，
 * 否则用户会把别家公司的资质当成自家公司的。
 */
export interface EntityRowView extends IcpRowView {
  /** 是否精确匹配查询主体；旧报告缺归属时也需复核 */
  related: boolean
  /** 后端给的匹配方式：exact_name / fuzzy / index_snapshot */
  matchKind: string
}

/** 按机构归组：同一机构下的多个口径合并成一张表 */
export interface EntityGroup {
  key: string
  institutionId: string
  institution: string
  channels: EntityChannelView[]
  rows: EntityRowView[]
  recordsCount: number
  /** 该组里「非精确匹配」的条数：组标题要据此提示「请核对主体名」 */
  unrelatedCount: number
  /** 该组最慢的口径耗时（并行口径下才是用户真实等待时间） */
  slowestMs: number
}

export function incomplete(channel: EntityChannelResult): boolean {
  return Boolean(channel.partial || channel.outcome === 'partial' || channel.pagination?.truncated || channel.pagination?.inconsistent)
}

function toChannelView(channel: EntityChannelResult, index: number): EntityChannelView {
  const records = Array.isArray(channel.records) ? channel.records : []
  const institutionId = channel.institution_id || channel.institution || 'unknown'
  const { visible, notListed } = splitRecords(records)
  return {
    key: `${institutionId}::${channel.channel_id || index}`,
    institutionId,
    institution: channel.institution || institutionId,
    channelId: channel.channel_id || '',
    channel: channel.channel || channel.channel_id || '未命名口径',
    sourceId: channel.source_id ?? null,
    recordsCount: visible.length,
    notice: channelNotice(channel),
    partial: incomplete(channel),
    notListed,
    unrelatedCount: visible.filter((record) => record.related !== true).length,
    ok: Boolean(channel.ok),
    negative: Boolean(channel.ok) && !incomplete(channel) && records.length === 0,
    elapsedMs: typeof channel.elapsed_ms === 'number' ? channel.elapsed_ms : null,
    // 同一份聚合里不同口径的 record.id 可能撞车：补上口径序号保证行 key 唯一
    rows: toIcpRows(visible).map((row, rowIndex) => ({
      ...row,
      key: `${row.key}#${index}-${rowIndex}`,
      // 只认可明确的主体匹配，旧报告不能补推归属。
      related: row.raw.related === true,
      matchKind: String(row.raw.match_kind ?? (row.raw.related !== true ? 'fuzzy' : '')),
    })) as EntityRowView[],
    error: normalizeChannelError(channel.error),
  }
}

/** 有记录的口径 → 按机构分组的表格数据；顺序沿用后端返回的顺序（后端按优先级排好） */
export function buildGroups(result: EntityLookupResponse | null | undefined): EntityGroup[] {
  if (!result) return []
  const channels = Array.isArray(result.channels) ? result.channels : []
  const order: string[] = []
  const bucket = new Map<string, EntityGroup>()

  channels.forEach((channel, index) => {
    const view = toChannelView(channel, index)
    // 0 条记录的口径不占表格（进「未取到」块），否则会出现一堆空表
    if (!view.rows.length) return
    const groupKey = view.institutionId
    let group = bucket.get(groupKey)
    if (!group) {
      group = {
        key: groupKey,
        institutionId: view.institutionId,
        institution: view.institution,
        channels: [],
        rows: [],
        recordsCount: 0,
        unrelatedCount: 0,
        slowestMs: 0,
      }
      bucket.set(groupKey, group)
      order.push(groupKey)
    }
    group.channels.push(view)
    group.rows.push(...view.rows)
    group.recordsCount += view.rows.length
    group.unrelatedCount += view.unrelatedCount
    group.slowestMs = Math.max(group.slowestMs, view.elapsedMs ?? 0)
  })

  return order.map((key) => bucket.get(key)!)
}

/** 「未取到」的条目：失败 / 被拦，以及「已应答但无记录」这种负证据 */
export interface EntityMissingItem {
  key: string
  institutionId: string
  institution: string
  channelId: string
  channel: string
  kind: string
  label: string
  message: string
  /** true = 源站已应答但本次无记录（负证据，不是失败） */
  negative: boolean
  /** 该口径只有「未列入」结论时的条数（>0 时说明查过了、明确不在名单里） */
  notListed: number
}

export function channelNotice(channel: EntityChannelResult): string {
  const page = channel.pagination
  const details = []
  if (channel.partial || channel.outcome === 'partial' || page?.truncated || page?.inconsistent) {
    const total = page?.total == null ? '' : ` / 检索总数 ${page.total} 条`
    details.push(`结果不完整，已返回 ${page?.returned ?? channel.records.length} 条${total}`)
    if (page?.inconsistent) details.push('源站分页数据不一致')
  }
  if (channel.hint) details.push(channel.hint)
  details.push(...(channel.caveats ?? []))
  return [...new Set(details)].join(' · ')
}

export function buildMissing(result: EntityLookupResponse | null | undefined): EntityMissingItem[] {
  if (!result) return []
  const channels = Array.isArray(result.channels) ? result.channels : []
  return channels
    .map((channel, index) => ({ channel, view: toChannelView(channel, index) }))
    .filter(({ channel, view }) => !channel.ok || view.recordsCount === 0)
    .map(({ channel, view }) => {
      const negative = channel.ok && !view.error && !view.partial
      const label = channel.outcome === 'index_empty' || view.error?.kind === 'index_empty' ? '本地索引为空'
        : view.partial ? '结果不完整'
        : !negative ? '未能查询'
        : view.notListed || channel.outcome === 'not_listed' ? '源站明确未列入'
        : channel.outcome === 'snapshot_miss' ? '快照未命中'
        : channel.outcome === 'live_miss' ? '源站未命中' : '本次未命中'
      return {
        key: view.key,
        institutionId: view.institutionId,
        institution: view.institution,
        channelId: view.channelId,
        channel: view.channel,
        kind: view.partial ? 'partial' : negative ? (channel.outcome ?? 'not_found') : (view.error?.kind ?? 'unknown'),
        label,
        message: [...new Set([view.error?.message, view.notice].filter(Boolean))].join(' · ') || label,
        negative,
        notListed: view.notListed,
      }
    })
}

/**
 * 口径覆盖数：**全站唯一的一套计数口径**。
 *
 * 定义（页面、摘要、导出、概览都按这一条）：
 * - `queried` = 本次真正打出去的口径数 = `channels.length`（后端 summary.channels_total）；
 * - `skipped` = 按设计跳过、需要用户自己去查的口径数 = `skipped.length`；
 * - `total`   = **口径总数 = queried + skipped**（后端 summary 不含 skipped，所以前端加）；
 * - `ok`      = 有返回的口径数（优先取后端 summary.channels_ok）；
 * - `failed`  = queried - ok（被拦 / 超时 / 源不可用）；
 * - `negative`= 应答成功但 0 条可见记录（负证据，不算失败）。
 */
export interface EntityCoverage {
  queried: number
  skipped: number
  total: number
  ok: number
  failed: number
  partial: number
  negative: number
  /** ok 是否来自后端 summary；false 表示按 channels 兜底重算 */
  fromSummary: boolean
}

export function buildCoverage(result: EntityLookupResponse | null | undefined): EntityCoverage {
  if (!result) {
    return { queried: 0, skipped: 0, total: 0, ok: 0, failed: 0, partial: 0, negative: 0, fromSummary: false }
  }
  const channels = Array.isArray(result.channels) ? result.channels : []
  const queried = channels.length
  const skipped = Array.isArray(result.skipped) ? result.skipped.length : 0

  // 有返回口径数：后端 summary 是唯一真源；老后端没给时才按 channels 重算
  const summaryOk = result.summary?.channels_ok
  const fromSummary = typeof summaryOk === 'number'
  const computedOk = channels.filter((channel) => channel.ok).length
  const ok = Math.min(queried, Math.max(0, fromSummary ? Number(summaryOk) : computedOk))

  const partial = channels.filter(incomplete).length
  const negative = channels.filter(
    (channel) => channel.ok && !incomplete(channel) && !channel.records?.length && channel.outcome !== 'not_listed',
  ).length

  return { queried, skipped, total: queried + skipped, ok, failed: queried - ok, partial, negative, fromSummary }
}

/** 概览数据 = 记录统计 + 口径覆盖（覆盖数见 buildCoverage，不再另算一套） */
export interface EntityOverviewData extends EntityCoverage {
  totalRecords: number
  validCount: number
  revokedCount: number
  byCategory: { key: string; label: string; count: number }[]
  /** 并行口径下的真实等待时间 = 最慢的那个口径 */
  slowestMs: number
  categoryCount: number
  /** 「已核查、未列入名单」结论数（不计入 totalRecords） */
  notListedCount: number
  /**
   * 「可能不相关」条数：主体归属待核。
   * 这些行照常展示（上游确实返回了），但页面要标注并可筛选。
   */
  unrelatedCount: number
}

/**
 * 概览数字。
 *
 * 优先用后端 `summary`（唯一真源），只有在后端没给 / 给空了的时候
 * 才按 channels 重算一遍——前端不做第二套统计口径，只做兜底。
 */
export function buildOverview(result: EntityLookupResponse | null | undefined): EntityOverviewData {
  if (!result) {
    return {
      totalRecords: 0,
      validCount: 0,
      revokedCount: 0,
      byCategory: [],
      slowestMs: 0,
      categoryCount: 0,
      notListedCount: 0,
      unrelatedCount: 0,
      ...buildCoverage(null),
    }
  }

  const channels = Array.isArray(result.channels) ? result.channels : []
  // 负证据（not_listed）不进任何统计：它是否定性结论，不是一条资质
  const foundRecords = channels
    .flatMap((channel) => splitRecords(channel.records).visible)

  const summary = result.summary
  const rawByCategory = summary?.by_category ?? {}
  const byCategoryEntries = Object.entries(rawByCategory).filter(([, count]) => Number(count) > 0)

  const byCategory =
    byCategoryEntries.length > 0
      ? sortCategories(byCategoryEntries.map(([key]) => key)).map((key) => ({
          key,
          label: categoryMeta(key).label,
          count: Number(rawByCategory[key] ?? 0),
        }))
      : (() => {
          const counts = new Map<string, number>()
          for (const record of foundRecords) {
            counts.set(record.category, (counts.get(record.category) ?? 0) + 1)
          }
          return sortCategories([...counts.keys()]).map((key) => ({
            key,
            label: categoryMeta(key).label,
            count: counts.get(key) ?? 0,
          }))
        })()

  const totalRecords = typeof summary?.total_records === 'number' ? summary.total_records : foundRecords.length
  const revokedCount =
    typeof summary?.revoked_count === 'number'
      ? summary.revoked_count
      : foundRecords.filter((record) => /注销|吊销|revoked|cancelled|invalid/i.test(`${record.status ?? ''}`))
          .length
  const validCount = summary?.valid_count ?? foundRecords.filter((r) =>
    r.related === true && r.status === 'valid' && (r.status_basis === 'source' || r.status_basis === 'expiry'),
  ).length

  return {
    totalRecords,
    validCount,
    revokedCount,
    byCategory,
    slowestMs: channels.reduce((max, channel) => Math.max(max, channel.elapsed_ms ?? 0), 0),
    categoryCount: byCategory.length,
    notListedCount:
      typeof summary?.not_listed_count === 'number'
        ? summary.not_listed_count
        : channels.reduce((sum, channel) => sum + splitRecords(channel.records).notListed, 0),
    unrelatedCount:
      typeof summary?.possibly_unrelated_count === 'number'
        ? summary.possibly_unrelated_count
        : foundRecords.filter((record) => record.related !== true).length,
    ...buildCoverage(result),
  }
}
