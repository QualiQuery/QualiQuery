/**
 * 「一键全查」(`POST /api/entity` / `GET /api/entity?format=md`) 的 mock 实现。
 *
 * 与真后端契约同构：一次输入 → 解析主体 → 并行打多个口径 → 逐口径结果 + 概览。
 *
 * mock 里刻意保留了四种真实会遇到的口径结局，这样「未取到」那一块在无后端时
 * 也能验收：
 * - 成功（网站备案 / 算法备案）；
 * - 需要人工验证码（增值电信许可）—— 对应 `captcha_required`；
 * - 被源站风控拦截（公安联网备案）—— 对应 `blocked`；
 * - 已应答但无记录（网络文化经营许可）—— 负证据，不是失败。
 */
import type {
  EntityChannelResult,
  EntityLookupResponse,
  EntityResolved,
  EntitySkippedItem,
  LicenseRecordWithRaw,
} from '@/api/types'
import { detectTarget, targetKindLabel } from '@/utils/detect'
import { formatDateTime } from '@/utils/datetime'

import { buildAlgorithmRecords, buildCqPermitRecords, buildIcpRecords, hashString } from './fixtures'

/** 机构 id 与 mock/institutions.ts 对齐，页面才能把「去机构速查」链回真实入口 */
const INSTITUTION = {
  miit: '工业和信息化部',
  cac: '国家互联网信息办公室',
  mps: '公安部',
  mct: '文化和旅游部',
  samr: '国家市场监督管理总局',
} as const

function usccFrom(seedText: string): string {
  const seed = hashString(seedText)
  // 18 位：2 位登记管理部门/类别 + 6 位行政区划 + 9 位组织机构代码 + 1 位校验
  const region = String(110000 + (seed % 800000))
  const orgCode = String(1000000 + (seed % 8999999))
  return `91${region}MA${orgCode}X`
}

/**
 * 域名 → 主办单位。
 *
 * 真后端会把域名拿去查网站备案、取回主办单位；mock 没有那个数据源，
 * 所以给几个常见域名写死主办单位，剩下的按种子造一个公司名——
 * 目的是让「域名 → 主体」这条链路在演示里读得通，不是真的解析。
 */
const KNOWN_DOMAINS: Record<string, string> = {
  'baidu.com': '北京百度网讯科技有限公司',
  'www.baidu.com': '北京百度网讯科技有限公司',
  'qq.com': '深圳市腾讯计算机系统有限公司',
  'tencent.com': '深圳市腾讯计算机系统有限公司',
  'taobao.com': '浙江淘宝网络有限公司',
  'tmall.com': '浙江天猫网络有限公司',
  'jd.com': '北京京东叁佰陆拾度电子商务有限公司',
  'weibo.com': '北京微梦创科网络技术有限公司',
}

function entityNameFor(value: string, kind: string): string {
  if (kind === 'entity_name') return value
  if (kind === 'domain') {
    const known = KNOWN_DOMAINS[value.toLowerCase()]
    if (known) return known
  }
  return buildIcpRecords(value, kind)[0]?.unitName ?? value
}

/** 把最后一条改成「已注销」：概览里的 revoked_count 需要一条真实可点的证据 */
function withOneRevoked(records: LicenseRecordWithRaw[]): LicenseRecordWithRaw[] {
  const copy = records.map((record) => ({ ...record }))
  const target = copy[copy.length - 1]
  if (target) target.status = '注销'
  return copy
}

/**
 * mock 里的主体匹配标记（真后端由 `_mark_related` 生成）。
 *
 * 留一条 `related:false` 的模糊匹配：上游模糊检索会带回「华腾讯联」这种
 * 名字里带「腾讯」但根本不是同一家的公司，页面必须能演示「非精确匹配」标注。
 */
function markMatch(
  records: LicenseRecordWithRaw[],
  kind: 'exact' | 'snapshot',
  fuzzyIndex = -1,
): LicenseRecordWithRaw[] {
  return records.map((record, index) => {
    if (kind === 'snapshot') return { ...record, related: true, match_kind: 'index_snapshot' }
    if (index === fuzzyIndex) {
      return { ...record, unitName: '北京华腾讯联网络科技有限公司', related: false, match_kind: 'fuzzy' }
    }
    return { ...record, related: true, match_kind: 'exact_name' }
  })
}

/**
 * 造一份聚合结果。
 *
 * 同步返回（不睡）：sleep 放在 mock/index.ts 的请求层，和别的 mock 端点一致，
 * 这样 markdown 导出与 json 查询共享同一份数据。
 */
export function mockEntityLookup(rawValue: string): EntityLookupResponse {
  const value = rawValue.trim()
  const detected = detectTarget(value)
  const kind = detected.kind
  const name = entityNameFor(value, kind)
  const uscc = kind === 'uscc' ? value.toUpperCase() : kind === 'domain' ? null : usccFrom(name)

  const resolved: EntityResolved = {
    kind,
    value: detected.normalized || value,
    entity_name: name,
    uscc,
  }

  // 主办单位统一成解析出来的主体：域名查到的备案记录必须和实体卡说同一家公司
  const icpRecords = withOneRevoked(buildIcpRecords(value, kind === 'entity_name' ? 'entity_name' : 'domain')).map(
    (record) => ({ ...record, unitName: name }),
  )
  // 最后一条故意留成「模糊匹配带回来的、别家公司」：用来演示「非精确匹配」标注
  const icpMarked = markMatch(icpRecords, 'exact', icpRecords.length - 1)
  const algorithmRecords = markMatch(buildAlgorithmRecords(name), 'exact')
  const seed = hashString(value)

  const channels: EntityChannelResult[] = [
    {
      institution_id: 'miit',
      institution: INSTITUTION.miit,
      channel_id: 'icp_web',
      channel: '网站备案',
      source_id: 'miit_icp',
      ok: true,
      elapsed_ms: 1500 + (seed % 900),
      records_count: icpMarked.length,
      records: icpMarked,
      error: null,
    },
    {
      institution_id: 'cac',
      institution: INSTITUTION.cac,
      channel_id: 'algorithm',
      channel: '算法备案',
      source_id: 'cac_filing',
      ok: true,
      elapsed_ms: 1900 + (baseSeed(name) % 1200),
      records_count: algorithmRecords.length,
      records: algorithmRecords,
      error: null,
    },
    {
      institution_id: 'miit',
      institution: INSTITUTION.miit,
      channel_id: 'vatsc',
      channel: '增值电信业务许可',
      source_id: 'vatsc',
      ok: false,
      elapsed_ms: 860,
      // 这个口径会把失败当成业务错误返回：归档理由见 README
      records_count: 0,
      records: [],
      error: {
        kind: 'captcha_required',
        message: '该渠道需要人工输入验证码，聚合模式下无法代填',
      },
    },
    {
      institution_id: 'mps',
      institution: INSTITUTION.mps,
      channel_id: 'mps_beian',
      channel: '联网备案',
      source_id: 'mps_beian',
      ok: false,
      elapsed_ms: 2100,
      records_count: 0,
      records: [],
      error: { kind: 'blocked', message: 'HTTP 403 · 当前出口 IP 被源站风控拦截' },
    },
    {
      // 负证据：源站正常应答，但这个主体没有该类资质 —— 不能算失败
      institution_id: 'mct',
      institution: INSTITUTION.mct,
      channel_id: 'culture_operation',
      channel: '网络文化经营许可',
      source_id: 'mct_culture',
      ok: true,
      elapsed_ms: 1180,
      records_count: 0,
      records: [],
      error: null,
    },
  ]

  // 只有用 USCC 才查得动的旁路（重庆信用中国只认统一社会信用代码），
  // 顺带验证「同一机构多个口径」的归组。
  if (kind === 'uscc' && value.startsWith('9150')) {
    const permits = markMatch(buildCqPermitRecords(name, 'food_business'), 'snapshot')
    channels.push({
      institution_id: 'samr',
      institution: INSTITUTION.samr,
      channel_id: 'food_business',
      channel: '食品经营许可',
      source_id: 'cq_credit',
      ok: true,
      elapsed_ms: 1420,
      records_count: permits.length,
      records: permits,
      error: null,
    })
  }

  const found = channels.filter((channel) => channel.ok).flatMap((channel) => channel.records)
  const byCategory: Record<string, number> = {}
  for (const record of found) {
    byCategory[record.category] = (byCategory[record.category] ?? 0) + 1
  }
  const revoked = found.filter((record) =>
    /注销|吊销|revoked|cancelled|invalid/i.test(`${record.status ?? ''}`),
  ).length

  /**
   * 按设计跳过的口径（真后端 `_available_plan` 生成的那几条）。
   *
   * 这几条是「本次未查询」那块的演示数据：公司名输入时
   * 「违法违规查询」只认域名、「企业信用信息 / 增值电信」要人工过码、
   * 「食品经营许可」只认统一社会信用代码。
   */
  const skipped: EntitySkippedItem[] = [
    {
      institution: '工信部',
      channel: '违法违规查询',
      source: 'miit_icp',
      reason: '该口径只接受「域名」类型的输入',
    },
    {
      institution: '工信部',
      channel: '增值电信业务经营许可',
      source: 'vatsc',
      reason: '需要人工（验证码/行为验证），默认不在聚合里跑，可在机构速查页单独查',
    },
    {
      institution: '市场监管',
      channel: '企业信用信息',
      source: 'gsxt_credit',
      reason: '需要人工（验证码/行为验证），默认不在聚合里跑，可在机构速查页单独查',
    },
    {
      institution: '市场监管',
      channel: '食品经营许可',
      source: 'cq_credit',
      reason: '该源不接受「企业名称」类型的输入，请用统一社会信用代码查',
    },
  ]
  // 已经真跑过的口径不能同时出现在 skipped 里（否则口径总数会算重）
  const ranChannels = new Set(channels.map((channel) => channel.channel))
  const effectiveSkipped = skipped.filter((item) => !ranChannels.has(item.channel))

  return {
    ok: true,
    query: value,
    resolved,
    channels,
    skipped: effectiveSkipped,
    summary: {
      by_category: byCategory,
      total_records: found.length,
      valid_count: found.length - revoked,
      revoked_count: revoked,
      unknown_count: found.filter((record) => {
        const status = String(record.status ?? '')
        return !/valid|有效/.test(status) && !/注销|吊销|revoked|cancelled|invalid/i.test(status)
      }).length,
      not_listed_count: 0,
      possibly_unrelated_count: found.filter((record) => record.related === false).length,
      channels_total: channels.length,
      channels_ok: channels.filter((channel) => channel.ok).length,
    },
    elapsed_ms: Math.max(...channels.map((channel) => channel.elapsed_ms ?? 0)),
    query_value: name,
    generated_at: new Date().toISOString(),
  }
}

function baseSeed(text: string): number {
  return hashString(`entity:${text}`)
}

/* ------------------------------------------------------------------ */
/* Markdown（`GET /api/entity?...&format=md`）                          */
/* ------------------------------------------------------------------ */

function recordLine(record: LicenseRecordWithRaw): string {
  const parts = [
    record.license_no ?? '—',
    record.scope ?? '—',
    record.status ?? '—',
    record.source_id,
  ]
  // 模糊匹配带回来的记录必须标注：领导按这份清单办事，不能把别家的资质算给本公司
  const flag = record.related === false ? '（非精确匹配，请核对主体名）' : ''
  return `- ${parts.join(' · ')}${flag}`
}

/**
 * 真后端会返回一段可直接存档的 Markdown。
 * mock 这里保持「标题 + 概览 + 分口径清单 + 未取到」的同构，前端只管下载。
 */
export function entityMarkdown(result: EntityLookupResponse): string {
  const name = result.resolved.entity_name || result.resolved.value || result.query
  const lines: string[] = [`# ${name}`, '']
  lines.push(`- 查询词：${result.query}`)
  lines.push(`- 主体类型：${targetKindLabel(result.resolved.kind)}`)
  lines.push(`- 归一化值：${result.resolved.value}`)
  lines.push(`- 统一社会信用代码：${result.resolved.uscc ?? '—'}`)
  if (result.resolved.kind === 'domain') {
    lines.push(`- 解析来源：由域名 ${result.resolved.value} 解析主办单位`)
  }
  lines.push(`- 生成时间：${formatDateTime(result.generated_at)}`)
  lines.push('')

  lines.push('## 概览')
  lines.push('')
  lines.push(`- 总记录：${result.summary.total_records}`)
  lines.push(`- 有效：${result.summary.valid_count}`)
  lines.push(`- 已注销 / 吊销：${result.summary.revoked_count}`)
  const skipped = result.skipped ?? []
  lines.push(
    `- 口径：已查 ${result.channels.length} + 按设计未查 ${skipped.length} = 共 ${
      result.channels.length + skipped.length
    } 个；其中 ${result.summary.channels_ok ?? result.channels.filter((c) => c.ok).length} 个有返回`,
  )
  if (result.summary.possibly_unrelated_count) {
    lines.push(`- 可能不相关：${result.summary.possibly_unrelated_count} 条（模糊匹配带回来的记录）`)
  }
  lines.push('')

  const groups = new Map<string, EntityChannelResult[]>()
  for (const channel of result.channels) {
    if (!channel.ok || channel.records.length === 0) continue
    const bucket = groups.get(channel.institution) ?? []
    bucket.push(channel)
    groups.set(channel.institution, bucket)
  }
  for (const [institution, channels] of groups) {
    const total = channels.reduce((sum, channel) => sum + channel.records_count, 0)
    lines.push(`## ${institution}（${total} 条）`)
    lines.push('')
    for (const channel of channels) {
      const elapsed = channel.elapsed_ms === null ? '—' : `${(channel.elapsed_ms / 1000).toFixed(1)}s`
      lines.push(`### ${channel.channel} · ${channel.records_count} 条 · ${elapsed}`)
      lines.push('')
      for (const record of channel.records) lines.push(recordLine(record))
      lines.push('')
    }
  }

  const missing = result.channels.filter((channel) => !channel.ok || channel.records.length === 0)
  if (missing.length) {
    lines.push('## 未取到')
    lines.push('')
    for (const channel of missing) {
      const reason = channel.error
        ? `${channel.error.kind}：${channel.error.message}`
        : '已应答但本次无记录（负证据）'
      lines.push(`- ${channel.institution} · ${channel.channel}：${reason}`)
    }
    lines.push('')
  }

  if (skipped.length) {
    lines.push('## 本次未查询')
    lines.push('')
    for (const item of skipped) {
      lines.push(`- **${item.institution} · ${item.channel}**：${item.reason}`)
    }
    lines.push('')
  }

  return `${lines.join('\n')}\n`
}
