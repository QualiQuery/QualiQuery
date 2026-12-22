/**
 * 「一键全查」的文本产物：实体标题、解析来源说明、纯文本摘要、导出文件名、兜底 Markdown。
 *
 * 所有数字都来自 grouping.ts（唯一一套口径），这里不重算、不另起口径：
 * - 页面 → grouping.buildOverview / buildCoverage
 * - 摘要 / 兜底 Markdown → 同一个 buildOverview
 * - 口径覆盖 → buildCoverage（口径总数 = 已查 + 未查）
 */
import type { EntityLookupResponse, EntityResolved } from '@/api/types'
import { formatDateTime, formatDuration } from '@/utils/datetime'
import { targetKindLabel } from '@/utils/detect'
import { safeFilePart } from '@/utils/export'
import { statusText } from '@/utils/format'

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
  if (resolved.kind === 'domain') return `由域名 ${resolved.value} 解析主办单位`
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
  const parts = [`已查 ${coverage.queried} 个口径`]
  if (coverage.skipped) parts.push(`另有 ${coverage.skipped} 项按设计未查询`)
  parts.push(`共 ${coverage.total} 个口径，其中 ${coverage.ok} 个有返回`)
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
  return `资质全查-${label}-${reportStamp()}.md`
}

/** 打印 / 另存 PDF 时建议的文件名（浏览器「另存为」对话框的默认名） */
export function reportDocumentTitle(result: EntityLookupResponse | null | undefined): string {
  return `资质全查-${entityTitle(result) || '查询结果'}-${reportStamp()}`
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

  lines.push(`QualiQuery 一键全查 · ${title}`)
  lines.push(`主体类型：${targetKindLabel(result.resolved?.kind)} / ${resolutionText(result.resolved)}`)
  if (result.resolved?.uscc) lines.push(`统一社会信用代码：${result.resolved.uscc}`)
  if (result.query && result.query !== title) lines.push(`查询词：${result.query}`)
  lines.push(`总记录 ${overview.totalRecords} 条 · 有效 ${overview.validCount} · 已注销 ${overview.revokedCount}`)
  lines.push(`口径：${coverageText(result)}`)
  if (overview.unrelatedCount) {
    lines.push(`可能不相关：${overview.unrelatedCount} 条（上游模糊匹配带回来的，主体名里没有你查的词，请核对）`)
  }
  lines.push(`耗时：${elapsedText(overview.slowestMs)}（取最慢的一个口径）`)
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
    }
  }

  const failed = missing.filter((item) => !item.negative)
  const negative = missing.filter((item) => item.negative)
  if (failed.length) {
    lines.push('')
    lines.push('未取到（被拦 / 失败，不代表没有资质）：')
    for (const item of failed) {
      lines.push(`  · ${item.institution} · ${item.channel}：${item.kind}（${item.message}）`)
    }
  }
  if (negative.length) {
    lines.push('')
    lines.push(`查过但没有记录（${negative.length} 个口径，属于负证据）：`)
    lines.push(`  · ${negative.map((item) => `${item.institution}·${item.channel}`).join('、')}`)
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

/**
 * 后端可用的 Markdown 由服务端给（`GET /api/entity?format=md`），前端只负责下载。
 * 只有后端 404（端点没上线 / 部署的是旧版本）时才用这份本地兜底——
 * 结构对齐页面：主体信息 → 口径覆盖 → 分机构分口径表格 → 未取到 → 本次未查询。
 */
export function fallbackMarkdown(result: EntityLookupResponse): string {
  const overview = buildOverview(result)
  const groups = buildGroups(result)
  const missing = buildMissing(result)
  const skipped = Array.isArray(result.skipped) ? result.skipped : []
  const title = entityTitle(result)
  const lines: string[] = []

  lines.push(`# 资质全查：${title}`)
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
  lines.push(`- 有效：${overview.validCount} 条`)
  lines.push(`- 已注销 / 吊销：${overview.revokedCount} 条`)
  if (overview.notListedCount) lines.push(`- 已核查未列入名单：${overview.notListedCount} 项（结论，不计入总记录）`)
  if (overview.unrelatedCount) {
    lines.push(
      `- 可能不相关：${overview.unrelatedCount} 条（上游模糊匹配带回来的记录，主体名里没有你查的词；下方表格里标注「非精确匹配」）`,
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
      lines.push('| 编号 | 对象 / 主体 | 状态 | 起始 | 到期 | 来源 |')
      lines.push('| --- | --- | --- | --- | --- | --- |')
      for (const row of channel.rows) {
        lines.push(
          `| ${cell(row.licenseNo)} | ${cell(row.domain || row.unitName)}${
            row.related ? '' : '（非精确匹配）'
          } | ${cell(
            statusText(row.status),
          )} | ${cell(row.raw.issued_at)} | ${cell(row.raw.expires_at)} | ${cell(
            row.sourceId,
          )} |`,
        )
      }
      lines.push('')
    }
  }

  const failed = missing.filter((item) => !item.negative)
  if (failed.length) {
    lines.push('## 未取到（被拦 / 失败，不代表没有资质）')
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
    lines.push('> 这些口径源站已正常应答，只是该主体没有匹配记录 —— 这是负证据（查过了没有），不是查询失败。')
    lines.push('')
    for (const item of negative) {
      lines.push(`- ${item.institution} · ${item.channel}${item.notListed ? '（未列入名单）' : ''}`)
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

/* ------------------------------------------------------------------ */
/* 服务端 Markdown 的展示型修正（不改结构、不改数字）                    */
/* ------------------------------------------------------------------ */

/**
 * 服务端 Markdown 里的时间戳是 UTC 原样（`2026-12-21T16:14:51.372759+00:00`），
 * 而页面其余时间都是本地时间。下载前统一改成 `2026-12-22 00:14`，
 * 只做展示格式，不动任何数字与章节。
 */
export function localizeMarkdownTimes(text: string): string {
  return String(text ?? '').replace(
    /\b(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})\b/g,
    (_match, date: string, time: string) => `${date} ${time}`,
  )
}

/**
 * 服务端 Markdown 表格里的状态是码值（`valid` / `unknown` / `not_listed`）。
 * 页面用 `statusText` 翻成中文，导出的文档也翻一次，避免领导看到 `unknown`。
 */
export function humanizeMarkdownStatus(text: string): string {
  return String(text ?? '').replace(
    /\| (valid|expired|revoked|cancelled|pending|unknown|not_listed) \|/g,
    (_match, code: string) => `| ${statusText(code)} |`,
  )
}

/**
 * 服务端汇总行把「有返回口径数」写成了 `已查口径 A/B`（A = channels_ok，B = 已查 + 未查），
 * 语义与页面的「已查」不一致。这里只修这一处措辞：`已查口径 A/B` → `有返回口径 A/B`，
 * 让导出与页面说同一个意思（数字不动）。后端改文案后这段自然失效。
 */
export function normalizeCoverageWording(text: string): string {
  return String(text ?? '').replace(/已查口径\s*(\d+)\/(\d+)/g, '有返回口径 $1/$2')
}

/** 服务端 Markdown 落到用户手里之前的最后一道展示处理 */
export function prepareMarkdownForDownload(text: string): string {
  return normalizeCoverageWording(humanizeMarkdownStatus(localizeMarkdownTimes(text)))
}
