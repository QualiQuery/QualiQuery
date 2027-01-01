/**
 * ICP 查询类型（8 种入口）与上游字段归一化。
 * 8 种类型的文案集中在这里：新增/改名不需要翻页面。
 */
import type { IcpType, IcpUpstreamRow, LicenseRecordWithRaw } from '@/api/types'

import { formatDateTime } from './datetime'

export interface IcpTypeMeta {
  value: IcpType
  label: string
  /** 输入框 placeholder 用的示例 */
  placeholder: string
  /** 是否属于“违法违规”类 */
  illegal: boolean
}

export const ICP_TYPES: IcpTypeMeta[] = [
  { value: 'web', label: '网站', placeholder: '例如：baidu.com', illegal: false },
  { value: 'app', label: 'APP', placeholder: '例如：百度', illegal: false },
  { value: 'mapp', label: '小程序', placeholder: '例如：百度智能小程序', illegal: false },
  { value: 'kapp', label: '快应用', placeholder: '例如：百度快应用', illegal: false },
  { value: 'bweb', label: '违法违规网站', placeholder: '例如：xxx.com', illegal: true },
  { value: 'bapp', label: '违法违规 APP', placeholder: '例如：xxx', illegal: true },
  { value: 'bmapp', label: '违法违规小程序', placeholder: '例如：xxx', illegal: true },
  { value: 'bkapp', label: '违法违规快应用', placeholder: '例如：xxx', illegal: true },
]

export function icpTypeMeta(type: string | null | undefined): IcpTypeMeta | null {
  if (!type) return null
  return ICP_TYPES.find((item) => item.value === type) ?? null
}

export function icpTypeLabel(type: string | null | undefined): string {
  return icpTypeMeta(type)?.label ?? type ?? '—'
}

/** 结果表一行：LicenseRecord + ICP 透传字段归一化后的视图 */
export interface IcpRowView {
  key: string
  /** 资质类别：表格按它选列（见 stores/schema） */
  category: string
  domain: string
  unitName: string
  natureName: string
  mainLicence: string
  serviceLicence: string
  updateRecordTime: string
  sourceId: string
  cached: boolean
  observedAt: string
  licenseNo: string
  status: string
  confidence: number
  raw: LicenseRecordWithRaw
}

function pickString(...candidates: unknown[]): string {
  for (const item of candidates) {
    if (typeof item === 'string' && item.trim()) return item.trim()
  }
  return ''
}

/**
 * 后端把上游原始行放在 `payload` 里时不至于丢字段。
 * 两种形态（摊平 / 嵌套）都要认：这是契约里明确允许的演进方式。
 */
function payloadOf(record: LicenseRecordWithRaw): Record<string, unknown> {
  const payload = record.payload
  return payload && typeof payload === 'object' ? (payload as Record<string, unknown>) : {}
}

/**
 * 把 LicenseRecord 归一化成结果表行。
 *
 * 后端规范化后可能只给 scope/license_no，也可能把上游字段原样透传，
 * 两种形态都能显示——这是“后端字段演进不炸前端”的那一层。
 */
export function toIcpRow(record: LicenseRecordWithRaw, index: number): IcpRowView {
  const payload = payloadOf(record)
  const domain = pickString(record.domain, payload.domain, record.scope, record.license_no)
  return {
    key: record.id || `${record.source_id}-${index}`,
    category: record.category,
    domain,
    // 上游原始字段缺失时不做“看起来像”的替换（不拿 authority 冒充主办单位）
    unitName: pickString(record.unitName, record.unit_name, payload.unitName, payload.unit_name) || '—',
    natureName: pickString(record.natureName, record.nature_name, payload.natureName, payload.nature_name) || '—',
    mainLicence:
      pickString(record.mainLicence, record.main_licence, payload.mainLicence, payload.main_licence, record.license_no) ||
      '—',
    serviceLicence:
      pickString(record.serviceLicence, record.service_licence, payload.serviceLicence, payload.service_licence) || '—',
    updateRecordTime: formatDateTime(
      pickString(
        record.updateRecordTime,
        record.update_record_time,
        payload.updateRecordTime,
        payload.update_record_time,
        record.issued_at,
        record.observed_at,
      ),
    ),
    sourceId: record.source_id,
    cached: record.cached,
    observedAt: record.observed_at,
    licenseNo: record.license_no ?? '',
    status: record.status ?? '',
    confidence: record.confidence,
    raw: record,
  }
}

/** 上游原始行 → 结果表行（GET/POST /api/icp/{type} 透传时用） */
export function upstreamRowToView(row: IcpUpstreamRow, index: number): IcpRowView {
  const sourceId = 'miit_icp'
  const record: LicenseRecordWithRaw = {
    id: `up-${index}`,
    category: 'icp_beian',
    license_no: pickString(row.mainLicence) || null,
    scope: pickString(row.domain) || null,
    status: 'unknown',
    status_basis: 'hit',
    issued_at: pickString(row.updateRecordTime) || null,
    expires_at: null,
    authority: pickString(row.unitName) || null,
    source_id: sourceId,
    observed_at: pickString(row.updateRecordTime) || new Date().toISOString(),
    confidence: 0.95,
    cached: false,
    ...row,
  }
  return toIcpRow(record, index)
}

export function toIcpRows(records: LicenseRecordWithRaw[] | null | undefined): IcpRowView[] {
  return (records ?? []).map((record, index) => toIcpRow(record, index))
}
