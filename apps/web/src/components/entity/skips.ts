/**
 * 「本次未查询」的视图层：把后端 `skipped[]` 翻成用户看得懂、点得动的东西。
 *
 * 为什么需要这一层（而不是页面里直接渲染 `result.skipped`）：
 * 1. 后端只给机构**简称**和口径**名**，没有 id —— 想给「去机构速查页」的链接，
 *    必须按机构目录（`GET /api/institutions`）反查 `institutionId` / `channelId`；
 * 2. 后端 `reason` 里会带原始枚举（`domain` / `entity_name`）和面向开发者的
 *    `include_manual=true` 尾巴，直接贴给小白用户读不懂；
 * 3. 需要给每一条一个「为什么被跳过」的分类标签，让用户一眼扫完。
 */
import type { EntityLookupResponse, EntitySkippedItem, Institution } from '@/api/types'

/** 跳过原因的分类：只影响标签文案与配色，不改变后端给的具体原因 */
export type SkipTag = 'manual' | 'target' | 'other'

export interface EntitySkipView {
  key: string
  /** 机构：后端给的简称优先，反查到的机构全称做补充 */
  institution: string
  institutionFull: string | null
  institutionId: string | null
  channel: string
  channelId: string | null
  sourceId: string | null
  /** 展示给用户的原因（已把原始枚举翻成中文、去掉开发者尾巴） */
  reason: string
  /** 后端原文，折叠里给排查用 */
  rawReason: string
  tag: SkipTag
  tagLabel: string
  /** 能点动的机构速查地址：`/quick/{institutionId}?channel={channelId}`；反查不到为 null */
  quickLink: string | null
}

/**
 * 后端 `reason` 里可能出现的原始枚举 → 用户话术。
 *
 * 例：`该源不接受「entity_name」类型的输入` → `该源不接受「企业名称」类型的输入`。
 */
const KIND_LABELS: Record<string, string> = {
  domain: '域名',
  entity_name: '企业名称',
  uscc: '统一社会信用代码',
  license_no: '许可证号',
  app_name: 'APP 名称',
}

/**
 * 把后端 reason 翻成人话。
 *
 * - 原始枚举换成中文（`domain` → 域名）；
 * - 去掉「或传 include_manual=true」这类只有联调时才有用的尾巴——
 *   用户在这一页拿到的是「去机构速查页」，不需要知道后端的开关名。
 */
export function humanizeSkipReason(raw: string): string {
  let text = String(raw ?? '')
    .replace(/\s+/g, ' ')
    .trim()
  for (const [kind, label] of Object.entries(KIND_LABELS)) {
    text = text.split(`「${kind}」`).join(`「${label}」`)
  }
  text = text.replace(/[；;，,]?\s*或传\s*include_manual\s*=\s*true/gi, '')
  return text.replace(/[；;，,]\s*$/, '').trim()
}

/** 原因分类：只按关键词判定，判不出来就归「其他原因」 */
export function classifySkipReason(reason: string): { tag: SkipTag; label: string } {
  if (/人工|验证码|行为验证/.test(reason)) return { tag: 'manual', label: '需要人工验证' }
  if (/只接受|不接受|不支持|只认/.test(reason)) return { tag: 'target', label: '输入类型不匹配' }
  return { tag: 'other', label: '按设计跳过' }
}

/** 机构目录反查索引：简称 / 全称 / source id 三条路都能落到机构与口径上 */
interface Catalog {
  byName: Map<string, Institution>
  bySource: Map<string, { institution: Institution; channelId: string }>
}

function buildCatalog(institutions: Institution[]): Catalog {
  const byName = new Map<string, Institution>()
  const bySource = new Map<string, { institution: Institution; channelId: string }>()
  for (const institution of institutions) {
    for (const name of [institution.id, institution.short, institution.label]) {
      if (name) byName.set(name, institution)
    }
    for (const channel of institution.channels ?? []) {
      // 一个 source 可能服务多个口径（海关两个口径共用一个源）：只记第一个，够用于跳转
      if (channel.source_id && !bySource.has(channel.source_id)) {
        bySource.set(channel.source_id, { institution, channelId: channel.id })
      }
    }
  }
  return { byName, bySource }
}

/**
 * 一条 skip 落到「机构 id + 口径 id」。
 *
 * 优先级：后端直接给的 id → 机构简称/全称匹配 → 口径名匹配 → source id 反查。
 * 全落空时不编一个点不动的按钮（页面只展示文字）。
 */
function resolveTargets(
  item: EntitySkippedItem,
  catalog: Catalog,
): { institution: Institution | null; channelId: string | null } {
  const explicitId = item.institution_id ?? ''
  const institution = explicitId
    ? (catalog.byName.get(explicitId) ?? null)
    : (catalog.byName.get(item.institution) ?? null)

  const explicitChannel = item.channel_id ?? ''
  if (explicitChannel && institution) {
    const hit = institution.channels.find((channel) => channel.id === explicitChannel)
    if (hit) return { institution, channelId: hit.id }
  }

  if (institution) {
    const hit = institution.channels.find((channel) => channel.label === item.channel)
    if (hit) return { institution, channelId: hit.id }
  }

  // 口径名在机构目录里改了措辞时，命中说明还能靠 source id 找到口径
  if (item.source) {
    const bySource = catalog.bySource.get(item.source)
    if (bySource) {
      return { institution: institution ?? bySource.institution, channelId: bySource.channelId }
    }
  }

  return { institution, channelId: null }
}

export function buildSkips(
  result: EntityLookupResponse | null | undefined,
  institutions: Institution[],
): EntitySkipView[] {
  const items = Array.isArray(result?.skipped) ? result!.skipped! : []
  if (!items.length) return []
  const catalog = buildCatalog(institutions)

  return items.map((item, index) => {
    const rawReason = String(item.reason ?? '')
    const reason = humanizeSkipReason(rawReason) || '按设计不在聚合查询里执行'
    const { tag, label } = classifySkipReason(reason)
    const { institution, channelId } = resolveTargets(item, catalog)
    const institutionId = institution?.id ?? null
    const quickLink =
      institutionId && channelId ? `/quick/${institutionId}?channel=${channelId}` : null

    return {
      key: `${item.source ?? item.institution}-${index}`,
      institution: item.institution || institution?.short || '未知机构',
      institutionFull: institution && institution.label !== item.institution ? institution.label : null,
      institutionId,
      channel: item.channel || channelId || '未命名口径',
      channelId,
      sourceId: item.source ?? null,
      reason,
      rawReason,
      tag,
      tagLabel: label,
      quickLink,
    }
  })
}
