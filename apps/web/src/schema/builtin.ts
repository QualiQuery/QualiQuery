/**
 * 内置列定义（前端兜底）。
 *
 * 唯一真源是后端 `GET /api/schema`；这里只是它在「接口不可用 / 本次请求失败」
 * 时的等价副本，让算法备案这类没有域名的类别也能按正确列渲染，
 * 而不是被 ICP 风格的通用列套住（算法名称、算法类型、备案日期会整列丢失）。
 *
 * 与后端契约逐字段一致：`key / label / wrap / width / fallback_keys / array /
 * enum / link / tag / soft / datetime`，并按 `source_id` 提供 variants。
 * 后端给了同 key 的定义时永远优先后端。
 */
import type { SchemaCategory, SchemaColumn } from '@/api/types'

/**
 * 算法类型码值 → 中文（**官方口径**：个性化推送类 / 生成合成类（深度合成）/ 排序精选类 /
 * 检索过滤类 / 调度决策类）。后端 schema 的 `enum` 是唯一真源，这里只补后端缺的码值。
 */
const ALG_TYPE_ENUM: Record<string, string> = {
  PERSONALIZED_RECOMMEND: '个性化推送类',
  GENERATIVE_SYNTHESIS: '生成合成类（深度合成）',
  SORTING_AND_SELECTION: '排序精选类',
  RETRIEVAL_FILTERING: '检索过滤类',
  DISPATCH_DECISION: '调度决策类',
  // 备案系统实际返回的三种拼写（后端 schema 的 enum 里暂时缺这几个值）：
  // 深合成接口给的是 GENERATE_SYNTHETIC，算法接口给的是 SORTING_CURATION / RETRIEVAL_FILTER。
  GENERATE_SYNTHETIC: '生成合成类（深度合成）',
  SORTING_CURATION: '排序精选类',
  RETRIEVAL_FILTER: '检索过滤类',
}

const SUBJECT_NATURE_ENUM: Record<string, string> = {
  ORGANIZATION: '企业/组织',
  PERSON: '个人',
}

const RECORD_STATUS_ENUM: Record<string, string> = {
  valid: '有效',
  expired: '已过期',
  revoked: '已注销',
  unknown: '未知',
  not_listed: '未列入（本次观测）',
}

/**
 * 网信办（算法 / 深合成 / 生成式 AI / 区块链）的状态码表：
 * 官方写「备案完成 / 备案注销」，和工信部的「有效」不是一套词，所以按**类别**给。
 */
export const CAC_STATUS_ENUM: Record<string, string> = {
  valid: '备案完成',
  revoked: '备案注销',
  expired: '已过期',
  unknown: '未知',
  not_listed: '未列入（本次观测）',
}

/** 每个类别尾部都有的两个次要列：数据源 + 观测时间 */
const SOFT_TAIL: SchemaColumn[] = [
  { key: 'source_id', label: '数据源', width: 1.2, soft: true },
  { key: 'observed_at', label: '观测时间', width: 1.2, soft: true, datetime: true },
]

/**
 * 公示内容：官方每行都有的「PDF 公示页」入口。
 * `payload.announceContentFile` 是相对路径（`/principalOrithm/additional/xxx.pdf`），
 * 后端给 `link` 模板拼成绝对地址；值为空时整格留空（见 utils/resultColumns.resolveCell）。
 */
const ANNOUNCE_COLUMN: SchemaColumn = {
  key: 'payload.announceContentFile',
  label: '公示内容',
  width: 0.9,
  link: 'https://beian.cac.gov.cn{value}',
  link_label: '查看公示',
}

const ALGORITHM_COLUMNS: SchemaColumn[] = [
  { key: 'payload.algName', label: '算法名称', wrap: true, width: 2.6 },
  { key: 'payload.subjectName', label: '主体', wrap: true, width: 2.2 },
  { key: 'payload.algType', label: '算法类型', width: 1.2, enum: ALG_TYPE_ENUM },
  ANNOUNCE_COLUMN,
  { key: 'license_no', label: '备案编号', wrap: true, width: 1.6 },
  { key: 'issued_at', label: '备案日期', width: 1.0 },
  { key: 'payload.subjectNature', label: '主体性质', width: 0.9, enum: SUBJECT_NATURE_ENUM },
  { key: 'payload.serialNumber', label: '批次', width: 0.7 },
  { key: 'status', label: '当前备案状态', width: 1.0, enum: CAC_STATUS_ENUM, tag: true },
  ...SOFT_TAIL,
]

/** 区块链备案：官方 6 列（服务名称 / 主体名称 / 服务内容 / 备案编号 / 备案日期 / 当前备案状态） */
const BLOCKCHAIN_COLUMNS: SchemaColumn[] = [
  { key: 'payload.serviceName', label: '服务名称', wrap: true, width: 2.2 },
  { key: 'payload.subjectName', label: '主体', wrap: true, width: 2.2 },
  { key: 'license_no', label: '备案编号', wrap: true, width: 1.8 },
  { key: 'payload.serviceContent', label: '服务角色 / 内容', wrap: true, width: 2.4 },
  { key: 'issued_at', label: '备案日期', width: 1.0 },
  { key: 'status', label: '当前备案状态', width: 1.0, enum: CAC_STATUS_ENUM, tag: true },
  ...SOFT_TAIL,
]

const ICP_COLUMNS: SchemaColumn[] = [
  { key: 'payload.domain', label: '域名', wrap: true, width: 1.8, fallback_keys: ['scope'] },
  { key: 'payload.unitName', label: '主办单位', wrap: true, width: 2.4 },
  { key: 'payload.natureName', label: '单位性质', width: 1.0 },
  { key: 'license_no', label: '备案号', wrap: true, width: 1.6 },
  { key: 'payload.serviceName', label: '服务名称', wrap: true, width: 1.6 },
  { key: 'payload.version', label: '版本', width: 0.7 },
  { key: 'issued_at', label: '审核通过', width: 1.1 },
  { key: 'payload.blackListLevel', label: '威胁等级', width: 0.8 },
  ...SOFT_TAIL,
]

const VATSC_COLUMNS: SchemaColumn[] = [
  { key: 'license_no', label: '许可证号', wrap: true, width: 1.8 },
  { key: 'payload.company_name', label: '企业名称', wrap: true, width: 2.2, fallback_keys: ['payload.COUNTERPART', 'scope'] },
  { key: 'payload.ywzl', label: '业务种类', wrap: true, width: 1.8, fallback_keys: ['payload.PERM_CONTENT'] },
  { key: 'payload.fgfw', label: '覆盖范围', wrap: true, width: 1.8 },
  { key: 'payload.faren', label: '法定代表人', width: 1.2, fallback_keys: ['payload.LEGAL_REP_NAME'] },
  { key: 'issued_at', label: '发证 / 生效', width: 1.1, fallback_keys: ['payload.PERM_EFF_DATE'] },
  { key: 'expires_at', label: '有效期至', width: 1.1, fallback_keys: ['payload.PERM_END_DATE'] },
  { key: 'authority', label: '发证机关', wrap: true, width: 1.8 },
  { key: 'status', label: '状态', width: 0.8, tag: true, enum: RECORD_STATUS_ENUM },
  ...SOFT_TAIL,
]

/** 批量/名单类口径：字段名与实时接口不同，必须按 source_id 选变体 */
const VATSC_BATCH_COLUMNS: SchemaColumn[] = [
  { key: 'payload.company', label: '企业名称', wrap: true, width: 2.2, fallback_keys: ['scope'] },
  { key: 'license_no', label: '许可证号', wrap: true, width: 1.6 },
  { key: 'payload.item', label: '申请事项', wrap: true, width: 2.4 },
  { key: 'payload.section', label: '名单分节', wrap: true, width: 2.0 },
  { key: 'payload.batch', label: '批次', width: 1.2 },
  ...SOFT_TAIL,
]

/** 重庆信用中国的行政许可：中文大写字段名 */
const CQ_VATSC_COLUMNS: SchemaColumn[] = [
  { key: 'license_no', label: '许可证 / 文书号', wrap: true, width: 1.8 },
  { key: 'payload.COUNTERPART', label: '企业名称', wrap: true, width: 2.2, fallback_keys: ['scope'] },
  { key: 'payload.ADMI_PERM_DECI_WRIT_NAME', label: '许可名称', wrap: true, width: 2.0 },
  { key: 'payload.PERM_CONTENT', label: '许可内容', wrap: true, width: 2.6 },
  { key: 'issued_at', label: '生效日期', width: 1.1, fallback_keys: ['payload.PERM_EFF_DATE'] },
  { key: 'expires_at', label: '有效期至', width: 1.1, fallback_keys: ['payload.PERM_END_DATE'] },
  { key: 'authority', label: '许可机关', wrap: true, width: 1.8, fallback_keys: ['payload.PERM_INST'] },
  { key: 'payload.LEGAL_REP_NAME', label: '法定代表人', width: 1.2 },
  { key: 'status', label: '当前状态', width: 0.9, tag: true },
  ...SOFT_TAIL,
]

const MPS_COLUMNS: SchemaColumn[] = [
  { key: 'payload.webnm', label: '网站名称', wrap: true, width: 1.8 },
  { key: 'payload.maindm', label: '域名', wrap: true, width: 1.6 },
  { key: 'license_no', label: '公安备案号', wrap: true, width: 1.8 },
  { key: 'payload.unitnm', label: '主办单位', wrap: true, width: 2.2 },
  { key: 'payload.unittype', label: '单位类型', width: 0.9 },
  { key: 'payload.webtype', label: '网站类型', width: 0.9 },
  { key: 'payload.department', label: '备案机关', wrap: true, width: 2.0 },
  { key: 'payload.audittime', label: '审核时间', width: 1.1 },
  // 子域名是数组：渲染成一行、过长随 wrap 换行
  { key: 'payload.webSiteStr', label: '子域名', wrap: true, width: 2.0, array: true },
  ...SOFT_TAIL,
]


/**
 * 未知类别的通用列：不假设任何类别专属字段，只展示规范化后一定有的。
 * 这是「后端没给列定义」时的最后一级兜底。
 */
export const GENERIC_COLUMNS: SchemaColumn[] = [
  { key: 'scope', label: '对象', wrap: true, width: 2 },
  { key: 'license_no', label: '编号', wrap: true, width: 1.6 },
  { key: 'status', label: '状态', tag: true, width: 0.8 },
  { key: 'authority', label: '发证机构', wrap: true, width: 1.6 },
  { key: 'issued_at', label: '签发日期', width: 1 },
  { key: 'source_id', label: '数据源', width: 1.2, soft: true },
  { key: 'observed_at', label: '观测时间', width: 1.2, soft: true, datetime: true },
]

export const BUILTIN_SCHEMA: Record<string, SchemaCategory> = {
  algorithm: { label: '算法备案', columns: ALGORITHM_COLUMNS, status_enum: CAC_STATUS_ENUM },
  deep_synthesis: { label: '深度合成备案', columns: ALGORITHM_COLUMNS, status_enum: CAC_STATUS_ENUM },
  genai: { label: '生成式 AI 备案', columns: ALGORITHM_COLUMNS, status_enum: CAC_STATUS_ENUM },
  blockchain: { label: '区块链信息服务备案', columns: BLOCKCHAIN_COLUMNS, status_enum: CAC_STATUS_ENUM },
  icp_beian: { label: 'ICP 备案', columns: ICP_COLUMNS },
  mps_beian: { label: '公安联网备案', columns: MPS_COLUMNS },
  vatsc: {
    label: '增值电信业务经营许可',
    columns: VATSC_COLUMNS,
    variants: {
      vatsc_batch: { columns: VATSC_BATCH_COLUMNS },
      cq_credit: { columns: CQ_VATSC_COLUMNS },
    },
  },
  food_production: { label: '食品生产许可', columns: GENERIC_COLUMNS },
  food_business: { label: '食品经营许可', columns: GENERIC_COLUMNS },
  medical_device_ops: { label: '医疗器械经营备案 / 许可', columns: GENERIC_COLUMNS },
  culture_operation: { label: '网络文化经营许可证', columns: GENERIC_COLUMNS },
  radio_tv_production: { label: '广播电视节目制作经营许可证', columns: GENERIC_COLUMNS },
  customs_credit: { label: '海关企业信用等级', columns: GENERIC_COLUMNS },
  customs_declaration: { label: '海关报关单位备案', columns: GENERIC_COLUMNS },
}

/** 列权重 → 像素宽（1 ≈ 118px；权重 2 的换行列 ≈ 236px 起） */
export function columnWidth(column: SchemaColumn): number {
  const weight = typeof column.width === 'number' && column.width > 0 ? column.width : 1.2
  const base = Math.round(weight * 118)
  return column.soft ? Math.max(96, base) : base
}
