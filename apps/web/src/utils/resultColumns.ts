/**
 * 列定义 → 单元格取值 / 展示文案。
 *
 * 规则集中在这里，表格、复制、导出、抽屉共用同一份口径，
 * 不允许某个组件自己 `row.payload?.algName` 拼字符串。
 */
import type { LicenseRecordWithRaw, SchemaColumn } from '@/api/types'
import { columnWidth } from '@/schema/builtin'

import { formatDateTime } from './datetime'
import { statusText, supportedStatus } from './format'

/** `payload.algName` 这类点号路径；取值时同时兼容摊平字段（`record.payload.algName` 与 `record.algName`） */
export function readPath(record: Record<string, unknown>, path: string): unknown {
  const segments = path.split('.').filter(Boolean)
  let current: unknown = record
  for (const segment of segments) {
    if (current === null || current === undefined) return undefined
    if (typeof current !== 'object') return undefined
    current = (current as Record<string, unknown>)[segment]
  }
  if (current !== undefined) return current
  // 后端可能把 payload 里的字段摊平到顶层：payload.algName 取不到时退回 algName
  if (segments.length > 1) {
    const flat = segments[segments.length - 1]
    const value = record[flat]
    if (value !== undefined) return value
  }
  return undefined
}

/** 任意值 → 可展示文本（不做“猜字段”式的兜底替换） */
export function toText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'string') return value.trim() || '—'
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  if (Array.isArray(value)) {
    const parts = value.map((item) => toText(item)).filter((item) => item !== '—')
    return parts.length ? parts.join(' / ') : '—'
  }
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value)
    } catch {
      return String(value)
    }
  }
  return String(value)
}

/** 空值判定：undefined / null / 空串 / 空数组都算没取到，用来走 fallback_keys */
export function isEmptyValue(value: unknown): boolean {
  if (value === null || value === undefined) return true
  if (typeof value === 'string') return value.trim() === ''
  if (Array.isArray(value)) return value.length === 0
  return false
}

/**
 * 按列定义取值：主 key → `fallback_keys`（按顺序取第一个非空）。
 *
 * 同一类别在不同数据源上的字段名可能完全不同（vatsc 的实时接口是
 * `payload.company_name`，重庆旁路是 `payload.COUNTERPART`），后端用
 * `fallback_keys` 表达这种「换源就换字段名」，前端不做硬编码猜测。
 */
export function readColumn(record: LicenseRecordWithRaw, column: SchemaColumn): unknown {
  const paths = [column.key, ...(column.fallback_keys ?? [])]
  for (const path of paths) {
    const value = readPath(record as unknown as Record<string, unknown>, path)
    if (!isEmptyValue(value)) return value
  }
  return undefined
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/
const DATE_LIKE_KEY = /(_at|date|time)$/i

/**
 * 日期列统一格式：`2025-09-10` 保持日期；带时分（ISO 观测时间）走 formatDateTime。
 * 不是日期样子的值原样返回，绝不做「看起来像日期」的替换。
 */
function formatMaybeDate(text: string, key: string): string {
  if (text === '—') return text
  if (ISO_DATE.test(text)) return text
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(text)) return formatDateTime(text)
  if (DATE_LIKE_KEY.test(key) && /^\d{10,13}$/.test(text)) {
    const numeric = Number(text)
    return formatDateTime(numeric)
  }
  return text
}

export interface CellView {
  /** 老值/码值原样（tooltip、复制用） */
  raw: string
  /** 给用户看的文本（enum 已翻译、日期已格式化） */
  text: string
  /** link 列拼好的 URL；空表示不是链接或者没有值 */
  href: string | null
  /** 状态列的语义色（tag 用） */
  statusKey: string | null
}

/**
 * 解析一份列定义时需要的外部上下文。
 *
 * 目前只有一件事：**类别级状态码表**。同一码值在不同监管口径下文案不同
 * （网信办「备案完成」/ 工信部「有效」），所以它挂在类别上，而不是列上。
 */
export interface ResolveContext {
  /** 类别级状态码表（`GET /api/schema` 的 `status_enum`）；缺省时回落列 enum → 全局标签 */
  statusEnum?: Record<string, string> | null
}

/**
 * 状态列文案，优先级：**类别 status_enum → 列 enum → 全局标签**。
 *
 * 为什么不能直接用列 enum：后端有的类别列上没写 enum（老类别），
 * 有的类别又必须按官方口径（「备案完成」）而不是通用词（「有效」）。
 */
function statusLabel(raw: string, column: SchemaColumn, context?: ResolveContext): string {
  return context?.statusEnum?.[raw] ?? column.enum?.[raw] ?? statusText(raw)
}

/** 一列在一个 record 上的展示结果 */
export function resolveCell(
  record: LicenseRecordWithRaw,
  column: SchemaColumn,
  context?: ResolveContext,
): CellView {
  const value = readColumn(record, column)
  // 数组列（例如公安备案的 payload.webSiteStr）：一行用「、」连接，过长随 wrap 换行
  const raw = Array.isArray(value)
    ? value.map((item) => toText(item)).filter((item) => item !== '—').join('、') || '—'
    : toText(value)
  let text: string
  if (column.datetime) {
    // datetime 列：只有日期时保持日期（不补 00:00），带时分的才格式化
    text = ISO_DATE.test(raw) ? raw : formatDateTime(raw)
  } else {
    text = formatMaybeDate(raw, column.key)
  }
  const statusKey = column.key === 'status' ? supportedStatus(record) : null

  if (statusKey && text !== '—') {
    text = statusLabel(statusKey, column, context)
  } else if (column.enum && text !== '—') {
    text = column.enum[text] ?? text
  }

  let href: string | null = null
  if (column.link) {
    if (raw !== '—') {
      href = /^https?:\/\//i.test(raw) ? raw : column.link.replace('{value}', raw)
    }
    // 没值就整格留空：不显示「—」，更不能拼出 https://…/ 这种打不开的空链接
    if (!href) text = ''
  }

  return { raw, text, href, statusKey }
}

/**
 * 这条列能不能**截断**（截断后必须带 tooltip 给完整值）。
 *
 * 三类列禁止截断：
 * - `wrap`：长文本列（主体 / 算法名称），换行显示是它的定义；
 * - `tag`：状态标签，截断后读不出状态；
 * - `link`：链接列，截断后只剩半个入口。
 */
export function allowsClip(column: SchemaColumn): boolean {
  return !column.wrap && !column.tag && !column.link
}

/** 表格里一列占多宽（权重已在 schema/builtin 统一换算） */
export function widthOf(column: SchemaColumn): number {
  return columnWidth(column)
}

/** 导出 / 复制用：一列 → 纯文本（链接列给 URL，便于二次处理） */
export function cellText(record: LicenseRecordWithRaw, column: SchemaColumn, context?: ResolveContext): string {
  const cell = resolveCell(record, column, context)
  return cell.href ?? cell.text
}

/* ------------------------------------------------------------------ */
/* 自动隐藏全空列                                                       */
/* ------------------------------------------------------------------ */

/**
 * 隐藏后列数不足 3 时退化的最小集合：对象 / 编号 / 状态。
 * 不能只留一列——那样表格比列表还难读。
 */
export const MINIMAL_COLUMNS: SchemaColumn[] = [
  {
    key: 'scope',
    label: '对象',
    wrap: true,
    width: 2,
    fallback_keys: [
      'payload.domain',
      'payload.webnm',
      'payload.company_name',
      'payload.COUNTERPART',
      'payload.maindm',
    ],
  },
  { key: 'license_no', label: '编号', wrap: true, width: 1.6, fallback_keys: ['payload.recordNo'] },
  { key: 'status', label: '状态', tag: true, width: 0.8 },
]

export interface ResolvedColumnSet {
  /** 真正要渲染的列（已剔除全空列） */
  visible: SchemaColumn[]
  /** 被隐藏的列：抽屉里仍然全量展示，这里只用于「N 列已隐藏」提示 */
  hidden: SchemaColumn[]
  /** 与 visible 对齐的单元格矩阵：cells[rowIndex][columnIndex] */
  cells: CellView[][]
}

/**
 * 拿到一组行后，按列定义逐列判断：**所有行都解析为空**的列直接隐藏。
 *
 * 为什么必须做：类别列定义是「并集」（ICP 的 APP 列和网站列混在一份里），
 * 某些渠道下必然有几列全空；不隐藏的话表格里一片空白，看起来像「数据丢了」。
 *
 * 隐藏只影响表格；「查看全部字段」抽屉走记录的原始字段，不受影响。
 *
 * 上下文只能**每组一份**（表格按「类别 + 源变体」分组，每组的 `status_enum` 不同），
 * 所以它不是全局状态，而是这个函数的参数。
 */
export function resolveColumns(
  rows: LicenseRecordWithRaw[],
  columns: SchemaColumn[],
  context?: ResolveContext,
): ResolvedColumnSet {
  if (rows.length === 0 || columns.length === 0) {
    return { visible: columns, hidden: [], cells: [] }
  }

  const matrix = rows.map((row) => columns.map((column) => resolveCell(row, column, context)))
  const visibleIndexes: number[] = []
  const hidden: SchemaColumn[] = []

  columns.forEach((column, index) => {
    const allEmpty = matrix.every((cells) => cells[index].raw === '—')
    if (allEmpty) hidden.push(column)
    else visibleIndexes.push(index)
  })

  // 只剩不到 3 列时退化：宁可给一套稳定最小集合，也不要在两列里猜
  if (visibleIndexes.length < 3) {
    const minimalMatrix = rows.map((row) => MINIMAL_COLUMNS.map((column) => resolveCell(row, column, context)))
    return { visible: MINIMAL_COLUMNS, hidden: columns, cells: minimalMatrix }
  }

  const visible = visibleIndexes.map((index) => columns[index])
  const cells = matrix.map((cells) => visibleIndexes.map((index) => cells[index]))
  return { visible, hidden, cells }
}

/* ------------------------------------------------------------------ */
/* 逐字段表（「查看全部字段」抽屉用）                                    */
/* ------------------------------------------------------------------ */

export interface FieldRow {
  /** 完整路径，如 payload.algName */
  key: string
  /** 展示用的键名（顶层键直接是键名） */
  label: string
  /** 层级，0 = 顶层，1 = payload 里的一层 */
  depth: number
  value: string
  /** 复制按钮复制的内容（对象就是 JSON） */
  copy: string
}

/** 记录本身的元字段排在最前，payload 展开在最后——稳定顺序，便于扫读 */
const PRIORITY_KEYS = [
  'category',
  'license_no',
  'scope',
  'status',
  'status_basis',
  'issued_at',
  'expires_at',
  'authority',
  'source_id',
  'observed_at',
  'confidence',
  'cached',
  'id',
]

/** 把一条记录摊平成「键 / 值」两列的行，对象只下钻一层（payload） */
export function recordFieldRows(record: LicenseRecordWithRaw): FieldRow[] {
  const rows: FieldRow[] = []
  const source = record as unknown as Record<string, unknown>
  const keys = Object.keys(source)
  const ordered = [
    ...PRIORITY_KEYS.filter((key) => keys.includes(key)),
    ...keys.filter((key) => !PRIORITY_KEYS.includes(key) && key !== 'payload'),
  ]

  for (const key of ordered) {
    const value = source[key]
    if (value === null || value === undefined) {
      rows.push({ key, label: key, depth: 0, value: '—', copy: '' })
      continue
    }
    const text = toText(value)
    rows.push({ key, label: key, depth: 0, value: formatMaybeDate(text, key), copy: text })
  }

  const payload = source.payload
  if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
    for (const [key, value] of Object.entries(payload as Record<string, unknown>)) {
      const text = toText(value)
      rows.push({ key: `payload.${key}`, label: key, depth: 1, value: text, copy: text })
    }
  } else if (payload !== undefined) {
    rows.push({ key: 'payload', label: 'payload', depth: 0, value: toText(payload), copy: toText(payload) })
  }

  return rows
}
