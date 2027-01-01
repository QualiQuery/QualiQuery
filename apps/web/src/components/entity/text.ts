/**
 * 「一键全查」的文本产物：实体标题、解析来源说明、纯文本摘要、导出文件名、兜底 Markdown。
 *
 * 所有数字都来自 grouping.ts（唯一一套口径），这里不重算、不另起口径：
 * - 页面 → grouping.buildOverview / buildCoverage
 * - 摘要 / 兜底 Markdown → 同一个 buildOverview
 * - 口径覆盖 → buildCoverage（口径总数 = 已查 + 未查）
 */
import type { EntityLookupResponse, EntityResolved } from '@/api/types'
import { categoryLabel } from '@/utils/category'
import { formatDateTime, formatDuration } from '@/utils/datetime'
import { targetKindLabel } from '@/utils/detect'
import { safeFilePart } from '@/utils/export'
import { statusText, supportedStatus } from '@/utils/format'

import { buildCoverage, buildGroups, buildMissing, buildOverview } from './grouping'

/** 卡片 / 摘要 / 文件名共用的标题：解析出的主体名优先，其次归一化值 */
export function entityTitle(result: EntityLookupResponse | null | undefined): string {
  if (!result) return ''
  return result.resolved?.entity_name || result.resolved?.value || result.query || ''
}

/**
 * 解析来源的一句话说明。
 *
 * 域名这条路径必须**显式**说明「先解析主办单位」——否则用户会以为
 * 自己在查域名本身，看不懂为什么结果是公司的资质。
 */
export function resolutionText(resolved: EntityResolved | null | undefined): string {
  if (!resolved) return '未返回解析结果'
  if (resolved.kind === 'domain') return resolved.note || (resolved.entity_name ? '通过 ICP 备案找到主办单位' : '未能确定主办单位')
  if (resolved.kind === 'entity_name') return '直接按企业名称查询'
  if (resolved.kind === 'uscc') return '直接按统一社会信用代码查询'
  return `按${targetKindLabel(resolved.kind)}查询`
}

export function elapsedText(ms: number | null | undefined): string {
  return formatDuration(ms)
}

/** 口径覆盖的一句话：全站唯一的说法，页面 / 摘要 / 导出都照抄这句 */
export function coverageText(result: EntityLookupResponse | null | undefined): string {
  const coverage = buildCoverage(result)
  if (!coverage.queried && !coverage.skipped) return '没有口径信息'
  const parts = [`查询任务 ${coverage.queried} 个`]
  if (result?.filtered_categories?.length) parts.unshift('仅查 ' + result.filtered_categories.map(categoryLabel).join('、'))
  if (coverage.skipped) parts.push(`另有 ${coverage.skipped} 项按设计未查询`)
  parts.push(`${coverage.ok} 个有返回`)
  if (coverage.partial) parts.push(`${coverage.partial} 个结果不完整`)
  if (result?.summary.stale_count) parts.push(`${result.summary.stale_count} 条索引待刷新`)
  if (coverage.failed) parts.push(`${coverage.failed} 个失败`)
  return parts.join(' · ')
}

/** `2026-12-22-0025`（本地时间，文件管理器里一眼能排序） */
function reportStamp(date = new Date()): string {
  const pad = (n: number) => (n < 10 ? `0${n}` : String(n))
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}-${pad(date.getHours())}${pad(
    date.getMinutes(),
  )}`
}

/**
 * 导出文件名：`资质全查-腾讯-2026-12-22-0025.md`
 *
 * 全中文 + 只有 `-` 和数字，Windows / macOS / 各种聊天工具里双击都能打开，
 * 也不会被浏览器当成「无扩展名文件」。
 */
export function markdownFilename(result: EntityLookupResponse | null | undefined): string {
  const label = safeFilePart(entityTitle(result) || '查询结果')
  return `${result?.filtered_categories?.length ? '指定范围资质' : '资质全查'}-${label}-${reportStamp(result?.generated_at ? new Date(result.generated_at) : undefined)}.md`
}

/** 打印 / 另存 PDF 时建议的文件名（浏览器「另存为」对话框的默认名） */
export function reportDocumentTitle(result: EntityLookupResponse | null | undefined): string {
  return `${result?.filtered_categories?.length ? '指定范围资质' : '资质全查'}-${entityTitle(result) || '查询结果'}-${reportStamp(result?.generated_at ? new Date(result.generated_at) : undefined)}`
}

/**
 * 纯文本摘要（「复制摘要」按钮）。
 *
 * 目标是能直接贴进聊天 / 工单：一句话结论 + 口径覆盖 + 分机构清单 + 未取到 + 未查询。
 */
export function summaryText(result: EntityLookupResponse): string {
  const overview = buildOverview(result)
  const groups = buildGroups(result)
  const missing = buildMissing(result)
  const skipped = Array.isArray(result.skipped) ? result.skipped : []
  const title = entityTitle(result)
  const lines: string[] = []

  lines.push(`QualiQuery 资质报告 · ${title}`)
  lines.push(`主体类型：${targetKindLabel(result.resolved?.kind)} / ${resolutionText(result.resolved)}`)
  if (result.resolved?.uscc) lines.push(`统一社会信用代码：${result.resolved.uscc}`)
  if (result.query && result.query !== title) lines.push(`查询词：${result.query}`)
  lines.push(`总记录 ${overview.totalRecords} 条 · 已核验有效 ${overview.validCount} · 已注销 ${overview.revokedCount}`)
  lines.push(`口径：${coverageText(result)}`)
  for (const conflict of result.summary.conflicts ?? []) {
    lines.push(`请复核证号 ${conflict.license_no}，来源状态不一致（${conflict.statuses.map(statusText).join(' / ')}）`)
  }
  if (overview.unrelatedCount) {
    lines.push(`主体待核：${overview.unrelatedCount} 条，未计入已核验有效`)
  }
  lines.push(`总耗时：${elapsedText(result.elapsed_ms)}`)
  lines.push(`生成时间：${formatDateTime(result.generated_at)}`)

  if (!overview.totalRecords) {
    lines.push('')
    lines.push('本次没有查到任何资质（记录 0 条）。')
  }

  for (const group of groups) {
    lines.push('')
    lines.push(`【${group.institution}】${group.recordsCount} 条`)
    for (const channel of group.channels) {
      lines.push(`  · ${channel.channel} ${channel.recordsCount} 条（${elapsedText(channel.elapsedMs)}）`)
      if (channel.notice) lines.push(`    ${channel.notice}`)
    }
  }

  const failed = missing.filter((item) => !item.negative)
  const negative = missing.filter((item) => item.negative)
  if (failed.length) {
    lines.push('')
    lines.push('未完成或结果不完整（不能证明没有资质）：')
    for (const item of failed) {
      lines.push(`  · ${item.institution} · ${item.channel}：${item.kind}（${item.message}）`)
    }
  }
  if (negative.length) {
    lines.push('')
    lines.push(`未命中或未列入（${negative.length} 个口径，未命中不能证明没有资质）：`)
    for (const item of negative) lines.push(`  · ${item.institution} · ${item.channel} · ${item.label}${item.message === item.label ? '' : `（${item.message}）`}`)
  }

  if (skipped.length) {
    lines.push('')
    lines.push(`本次未查询（${skipped.length} 项，按设计没有自动查，需要手动去对应站点查）：`)
    for (const item of skipped) {
      lines.push(`  · ${item.institution} · ${item.channel}：${item.reason}`)
    }
  }

  return lines.join('\n')
}

/* ------------------------------------------------------------------ */
/* 兜底 Markdown（后端 `format=md` 不可用时才会走到这里）                */
/* ------------------------------------------------------------------ */

/** Markdown 表格单元格：`|` 与换行必须处理，否则整张表会串列 */
function cell(value: unknown): string {
  const text = value === null || value === undefined ? '' : String(value)
  return text.replace(/\|/g, '／').replace(/\r?\n/g, ' ').trim()
}

/** 旧后端未附报告时，仅以当前快照生成 Markdown。 */
export function fallbackMarkdown(result: EntityLookupResponse): string {
  const overview = buildOverview(result)
  const groups = buildGroups(result)
  const missing = buildMissing(result)
  const skipped = Array.isArray(result.skipped) ? result.skipped : []
  const title = entityTitle(result)
  const lines: string[] = []

  lines.push(`# 资质报告：${title}`)
  if (result.filtered_categories?.length) lines.push('- 查询范围：' + result.filtered_categories.map(categoryLabel).join('、'))
  lines.push('')
  lines.push(`- 查询词：\`${result.query}\``)
  lines.push(`- 主体类型：${targetKindLabel(result.resolved?.kind)}（${resolutionText(result.resolved)}）`)
  if (result.resolved?.uscc) lines.push(`- 统一社会信用代码：\`${result.resolved.uscc}\``)
  lines.push(`- 生成时间：${formatDateTime(result.generated_at)}（本地时间）`)
  lines.push('')

  lines.push('## 口径覆盖')
  lines.push('')
  lines.push(`- 本次实际查询：${overview.queried} 个口径`)
  lines.push(`- 按设计未查询：${overview.skipped} 项（需手动去对应站点查）`)
  lines.push(`- **口径总数：${overview.total}**（= 已查 ${overview.queried} + 未查 ${overview.skipped}）`)
  lines.push(`- 有返回：${overview.ok} 个 · 失败：${overview.failed} 个 · 应答但无记录：${overview.negative} 个`)
  lines.push('')

  lines.push('## 汇总')
  lines.push('')
  lines.push(`- 总记录：${overview.totalRecords} 条`)
  lines.push(`- 已核验有效：${overview.validCount} 条`)
  lines.push(`- 已注销 / 吊销：${overview.revokedCount} 条`)
  for (const conflict of result.summary.conflicts ?? []) {
    lines.push(`- 状态冲突：${cell(conflict.license_no)}（${conflict.statuses.map(statusText).join(' / ')}），请人工核对`)
  }
  if (overview.notListedCount) lines.push(`- 已核查未列入名单：${overview.notListedCount} 项（结论，不计入总记录）`)
  if (overview.unrelatedCount) {
    lines.push(
      `- 主体待核：${overview.unrelatedCount} 条，未计入已核验有效`,
    )
  }
  lines.push('')

  if (!overview.totalRecords) {
    lines.push('> 本次没有查到任何资质记录。可能原因：名称写法与实际主体不一致 / 源站拦截或需要人工验证 / 该主体确实没有这类资质。')
    lines.push('')
  }

  for (const group of groups) {
    lines.push(`## ${group.institution}（${group.recordsCount} 条）`)
    lines.push('')
    for (const channel of group.channels) {
      lines.push(`### ${channel.channel} —— ${channel.recordsCount} 条`)
      lines.push('')
      if (channel.notice) lines.push(`> ${cell(channel.notice)}`, '')
      lines.push('| 编号 | 对象 / 主体 | 状态 | 依据 | 起始 | 到期 | 来源 | 观测时间 |')
      lines.push('| --- | --- | --- | --- | --- | --- | --- | --- |')
      for (const row of channel.rows) {
        lines.push(
          `| ${cell(row.licenseNo)} | ${cell(row.domain || row.unitName)}${
            row.related ? '' : '（主体待核）'
          } | ${cell(
            statusText(supportedStatus(row.raw)),
          )} | ${row.raw.status_basis === 'source' ? '源站状态' : row.raw.status_basis === 'expiry' ? '有效期推算' : '仅有记录'} | ${cell(row.raw.issued_at)} | ${cell(row.raw.expires_at)} | ${cell(
            row.sourceId,
          )} | ${formatDateTime(row.raw.observed_at)} |`,
        )
      }
      lines.push('')
    }
  }

  const failed = missing.filter((item) => !item.negative)
  if (failed.length) {
    lines.push('## 未完成或结果不完整（不能证明没有资质）')
    lines.push('')
    for (const item of failed) {
      lines.push(`- **${item.institution} · ${item.channel}**（${item.kind}）：${item.message}`)
    }
    lines.push('')
  }

  const negative = missing.filter((item) => item.negative)
  if (negative.length) {
    lines.push(`## 查过但没有记录（${negative.length} 个口径）`)
    lines.push('')
    lines.push('> 未命中不能证明没有资质，请核对来源范围和快照时间。')
    lines.push('')
    for (const item of negative) {
      lines.push(`- ${item.institution} · ${item.channel} · ${item.label}${item.message === item.label ? '' : `（${cell(item.message)}）`}`)
    }
    lines.push('')
  }

  if (skipped.length) {
    lines.push(`## 本次未查询（${skipped.length} 项）`)
    lines.push('')
    lines.push('> 这些口径按设计没有自动查询，需要手动去对应机构速查页查一遍。')
    lines.push('')
    for (const item of skipped) {
      lines.push(`- **${item.institution} · ${item.channel}**：${item.reason}`)
    }
    lines.push('')
  }

  lines.push('> 数据来自各政府网站的公开发布内容，非官方接口；以源站为准。')
  lines.push('')
  return lines.join('\n')
}
