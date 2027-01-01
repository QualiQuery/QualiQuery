/** 展示层小工具：百分比、截断、JSON 序列化、置信度文案。 */

export const EMPTY = '—'

export function percent(rate: number | null | undefined, digits = 1): string {
  if (rate === null || rate === undefined || Number.isNaN(rate)) return EMPTY
  return `${(rate * 100).toFixed(digits)}%`
}

export function truncateMiddle(value: string, head = 10, tail = 6): string {
  if (value.length <= head + tail + 3) return value
  return `${value.slice(0, head)}…${value.slice(-tail)}`
}

export function prettyJson(value: unknown): string {
  if (value === undefined) return ''
  try {
    return JSON.stringify(value, null, 2) ?? ''
  } catch {
    return String(value)
  }
}

/** 置信度文案：只做证据强度的翻译，不做“可信/不可信”的断言 */
export function confidenceLabel(confidence: number | null | undefined): string {
  if (confidence === null || confidence === undefined) return EMPTY
  if (confidence >= 0.9) return '强证据'
  if (confidence >= 0.7) return '中证据'
  if (confidence > 0) return '弱证据'
  return '无证据'
}

export function confidenceTone(confidence: number | null | undefined): 'success' | 'warning' | 'error' | 'default' {
  if (confidence === null || confidence === undefined) return 'default'
  if (confidence >= 0.9) return 'success'
  if (confidence >= 0.7) return 'warning'
  if (confidence > 0) return 'error'
  return 'default'
}

/** 状态标签颜色：有/无/未接入 三态保持一致语义 */
const STATUS_TEXT: Record<string, string> = {
  valid: '有效',
  expired: '已过期',
  revoked: '已注销 / 吊销',
  hit: '仅命中',
  cancelled: '已注销',
  pending: '待审核',
  unknown: '未知',
  not_listed: '未列入（本次观测）',
  not_found: '无记录',
}

/** 保留原字段供复核，缺依据的状态不能作为已核验的结论展示。 */
export function supportedStatus(record: { status: string | null; status_basis?: string | null }): string {
  const status = record.status || 'unknown'
  if (['valid', 'expired', 'revoked', '有效'].includes(status) &&
      !['source', 'expiry'].includes(record.status_basis ?? '')) return 'hit'
  return status === 'unknown' && record.status_basis === 'hit' ? 'hit' : status
}

/** 后端可能给英文枚举（valid/expired），统一翻成中文展示 */
export function statusText(status: string | null | undefined): string {
  if (!status) return EMPTY
  const key = status.trim().toLowerCase()
  return STATUS_TEXT[key] ?? status
}

export function recordStatusTone(status: string | null | undefined): 'success' | 'warning' | 'default' | 'error' {
  if (!status) return 'default'
  const value = statusText(status)
  if (/(有效|正常|在营|存续|通过|已备案)/.test(value)) return 'success'
  if (/(即将|待|变更|异常|未列入)/.test(value)) return 'warning'
  if (/(注销|吊销|失效|过期|停业)/.test(value)) return 'error'
  return 'default'
}

/**
 * 复制到剪贴板。
 *
 * `navigator.clipboard` 只在安全上下文（https / localhost）可用；
 * 内网用 http://192.168.x.x 打开时它是 undefined，所以必须有 execCommand 兜底，
 * 否则「复制」在一些部署环境里会静默失效。
 */
export function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    return navigator.clipboard
      .writeText(text)
      .then(() => true)
      .catch(() => legacyCopy(text))
  }
  return Promise.resolve(legacyCopy(text))
}

/** 老路子：临时 textarea + execCommand('copy')，用完即删 */
function legacyCopy(text: string): boolean {
  if (typeof document === 'undefined') return false
  try {
    const area = document.createElement('textarea')
    area.value = text
    area.setAttribute('readonly', '')
    area.style.position = 'fixed'
    area.style.top = '-1000px'
    area.style.left = '-1000px'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    area.setSelectionRange(0, area.value.length)
    const ok = document.execCommand('copy')
    area.remove()
    return ok
  } catch {
    return false
  }
}
