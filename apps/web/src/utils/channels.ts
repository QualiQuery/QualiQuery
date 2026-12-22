/**
 * 三级信息架构的归一化：部门 → 口径（渠道）→ 数据源。
 *
 * 后端新契约在 `channel.sources[]` 里给「同一口径的多个数据源」；
 * 老契约只有 `channel.source_id`。这里把两种形态收敛成同一份
 * `ResolvedSource[]`，页面和结果区不用分叉判断。
 */
import type { Institution, InstitutionChannel, QuickSourceSpec, Source } from '@/api/types'

export interface ResolvedSource extends QuickSourceSpec {
  /** true = 由老契约的 source_id + /api/sources 合成，不是后端显式给的 */
  derived: boolean
}

function captchaOf(source: Source | undefined): string | null {
  if (!source) return null
  if (typeof source.captcha === 'string' && source.captcha) return source.captcha
  const requires = source.requires ?? []
  const hit = requires.find((item) => item.startsWith('captcha'))
  return hit ? hit.replace(/^captcha:?/, '') || 'required' : 'none'
}

/** 老契约兜底：用一个 source_id 合成单源，字段尽量从 /api/sources 里推 */
function deriveFromSourceId(sourceId: string, byId: Record<string, Source>, channelAvailable: boolean): ResolvedSource | null {
  if (!sourceId) return null
  const source = byId[sourceId]
  const captcha = captchaOf(source)
  const requiresCaptcha = Boolean(captcha && captcha !== 'none')
  return {
    id: sourceId,
    label: source?.label ?? sourceId,
    available: channelAvailable,
    // 要人工过码 = 不能无人值守自动跑
    auto: !requiresCaptcha,
    // lookup 才是现场回源；index 是本地索引（快照）
    realtime: source ? source.channel === 'lookup' : false,
    captcha,
    note: source?.caveats?.length ? source.caveats[0] : null,
    derived: true,
  }
}

/** 一个口径下可选的数据源；空数组表示这个口径没有任何可用源 */
export function resolveChannelSources(
  channel: InstitutionChannel | null | undefined,
  byId: Record<string, Source>,
): ResolvedSource[] {
  if (!channel) return []
  const declared = channel.sources ?? []
  if (declared.length > 0) {
    return declared.map((source) => ({
      id: source.id,
      label: source.label || source.id,
      available: source.available !== false && channel.available,
      auto: Boolean(source.auto),
      realtime: Boolean(source.realtime),
      captcha: source.captcha ?? null,
      note: source.note ?? null,
      derived: false,
    }))
  }
  const derived = deriveFromSourceId(channel.source_id, byId, channel.available)
  return derived ? [derived] : []
}

/** 默认数据源 = 第一个 available 的；全不可用时退回第一个，让页面还能解释原因 */
export function defaultSourceOf(list: ResolvedSource[]): ResolvedSource | null {
  return list.find((source) => source.available) ?? list[0] ?? null
}

/** 机构卡片上的「Y 个数据源」：按 source id 去重（同一源可以服务多个口径） */
export function institutionSourceCount(institution: Institution): number {
  const set = new Set<string>()
  for (const channel of institution.channels ?? []) {
    const declared = channel.sources ?? []
    if (declared.length) {
      for (const source of declared) set.add(source.id)
      continue
    }
    if (channel.source_id) set.add(channel.source_id)
  }
  return set.size
}

/** 自动/需人工 与 实时/快照 两个标签的文案 */
export function sourceModeTags(source: ResolvedSource): string[] {
  return [source.auto ? '自动' : '需人工', source.realtime ? '实时' : '快照']
}

/**
 * 由 `/api/sources` 的源声明推断「自动/需人工、实时/快照」。
 * 没有 `sources[]` 新契约时（例如顶栏数据源 pill 的 tooltip），这是唯一信息来源。
 */
export function sourceFlags(source: Source): { auto: boolean; realtime: boolean } {
  const captcha = captchaOf(source)
  return {
    // 要人工过码就不能无人值守自动跑
    auto: !(captcha && captcha !== 'none'),
    // lookup = 现场回源；index = 本地索引（快照）
    realtime: source.channel === 'lookup',
  }
}

/** 顶栏 tooltip 用的一行式标签，如「自动 · 实时」 */
export function sourceFlagLabel(source: Source): string {
  const flags = sourceFlags(source)
  return `${flags.auto ? '自动' : '需人工'} · ${flags.realtime ? '实时' : '快照'}`
}
