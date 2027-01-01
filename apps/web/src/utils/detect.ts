/**
 * 查询目标自动识别：域名 / 公司名 / 统一社会信用代码 / 备案号。
 *
 * 规则是启发式的，只用于**选择查询入口**，不用于断言命中
 * （DESIGN §2.2：宁可返回 unknown，也不靠字符串相似度猜结论）。
 * 后端会返回 resolved_target，前端识别只作为即时反馈。
 */
import type { TargetKind } from '@/api/types'

export interface ResolvedTarget {
  kind: TargetKind
  normalized: string
  /** 置信度仅用于前端提示措辞：high = 规则确定，low = 猜测 */
  confidence: 'high' | 'low'
}

const USCC_PATTERN = /^[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}$/

// 京ICP备12345678号-1 / 粤B2-20000001 / 京ICP证030173号
const LICENCE_PATTERN =
  /(?:ICP[备证]?|网文|网信算备|字|证|备|第|公网安备)[\[(〔（［A-Z\d－—–-]*\d{3,}|[AB]\d[－—–-]\d{6,}|[A-Z]{2,4}[－—–-]?[A-Z]?\d{6,14}|\d{3,}号(?:-\d+)?$/i

const DOMAIN_PATTERN =
  /^(?=.{3,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$/i

const CJK = /[\u4e00-\u9fa5]/

export function normalizeDomain(input: string): string {
  let value = input.trim().toLowerCase()
  value = value.replace(/^[a-z]+:\/\//, '')
  value = value.split(/[/?#]/)[0] ?? value
  value = value.replace(/:\d+$/, '')
  value = value.replace(/\.$/, '')
  return value
}

export function detectTarget(raw: string): ResolvedTarget {
  const value = raw.trim()
  if (!value) return { kind: 'entity_name', normalized: '', confidence: 'low' }

  const compact = value.replace(/\s+/g, '')

  if (USCC_PATTERN.test(compact.toUpperCase())) {
    return { kind: 'uscc', normalized: compact.toUpperCase(), confidence: 'high' }
  }

  const domain = normalizeDomain(value)
  if (!CJK.test(domain) && DOMAIN_PATTERN.test(domain)) {
    return { kind: 'domain', normalized: domain, confidence: 'high' }
  }

  if (LICENCE_PATTERN.test(compact) && !/(公司|集团|企业|中心)$/.test(compact)) {
    return { kind: 'license_no', normalized: compact, confidence: 'high' }
  }

  // 明确以 APP 结尾的短名，按 APP 名称处理
  if (!CJK.test(value) && /(?:^|\s)app$/i.test(value) && value.length <= 32) {
    return { kind: 'app_name', normalized: value, confidence: 'low' }
  }

  return { kind: 'entity_name', normalized: value, confidence: 'low' }
}

export const TARGET_KIND_LABEL: Record<TargetKind, string> = {
  domain: '域名',
  entity_name: '企业名称',
  uscc: '统一社会信用代码',
  license_no: '备案号 / 许可证号',
  app_name: 'APP / 小程序名称',
}

export function targetKindLabel(kind: string | null | undefined): string {
  if (!kind) return '未知'
  return TARGET_KIND_LABEL[kind as TargetKind] ?? kind
}

/** 主体详情页 key：域名用域名本身，其余用原值（后端 entity_key 约定） */
export function entityKeyFor(target: ResolvedTarget): string {
  return target.normalized
}
