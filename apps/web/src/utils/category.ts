/**
 * 资质类别元数据 —— 全站唯一的类别映射表。
 *
 * 加一个新类别 = 只改这个文件：顺序、中文名、颜色都在这里。
 * 其余组件（CategoryTag / LicenseMatrix / 结果表 / 源面板）都从
 * `categoryMeta()` 取值，不允许各自硬编码类别字符串。
 */

export type TagTone = 'default' | 'primary' | 'info' | 'success' | 'warning' | 'error'

export interface CategoryMeta {
  key: string
  /** 中文全称，用于矩阵行首列表头 */
  label: string
  /** 短名，用于标签与窄列 */
  short: string
  tone: TagTone
  /** 归属机构，帮助用户判断证据权威性 */
  authority: string
}

/** 矩阵行顺序 = 业务优先级顺序（P0 在前），未接入类别排在后面置灰 */
export const CATEGORY_ORDER: string[] = [
  'icp_beian',
  'mps_beian',
  'vatsc',
  'algorithm',
  'deep_synthesis',
  'genai',
  'blockchain',
  'culture_operation',
  'radio_tv_production',
  'medical_device_ops',
  'food_production',
  'food_business',
  'customs_declaration',
  'customs_credit',
  'patent',
  'software_copyright',
]

export const CATEGORY_META: Record<string, CategoryMeta> = {
  icp_beian: {
    key: 'icp_beian',
    label: 'ICP 备案',
    short: 'ICP',
    tone: 'primary',
    authority: '工业和信息化部',
  },
  mps_beian: {
    key: 'mps_beian',
    label: '公安联网备案',
    short: '公安备案',
    tone: 'info',
    authority: '公安部',
  },
  vatsc: {
    key: 'vatsc',
    label: '增值电信业务经营许可证',
    short: '增值电信',
    tone: 'success',
    authority: '省级通信管理局',
  },
  algorithm: {
    key: 'algorithm',
    label: '互联网信息服务算法备案',
    short: '算法备案',
    tone: 'warning',
    authority: '国家网信办',
  },
  deep_synthesis: {
    key: 'deep_synthesis',
    label: '深度合成服务算法备案',
    short: '深度合成',
    tone: 'warning',
    authority: '国家网信办',
  },
  genai: {
    key: 'genai',
    label: '生成式人工智能服务备案',
    short: '生成式 AI',
    tone: 'warning',
    authority: '国家网信办',
  },
  blockchain: {
    key: 'blockchain',
    label: '区块链信息服务备案',
    short: '区块链',
    tone: 'info',
    authority: '国家网信办',
  },
  culture_operation: {
    key: 'culture_operation',
    label: '网络文化经营许可证',
    short: '网络文化',
    tone: 'default',
    authority: '文化和旅游部',
  },
  radio_tv_production: {
    key: 'radio_tv_production',
    label: '广播电视节目制作经营许可证',
    short: '广电制作',
    tone: 'default',
    authority: '国家广播电视总局',
  },
  medical_device_ops: {
    key: 'medical_device_ops',
    label: '医疗器械经营备案 / 许可',
    short: '医疗器械',
    tone: 'error',
    authority: '国家药监局',
  },
  food_production: {
    key: 'food_production',
    label: '食品生产许可',
    short: '食品生产',
    tone: 'error',
    authority: '省级市场监管局',
  },
  food_business: {
    key: 'food_business',
    label: '食品经营许可',
    short: '食品经营',
    tone: 'error',
    authority: '省级市场监管局',
  },
  customs_declaration: {
    key: 'customs_declaration',
    label: '海关报关单位备案',
    short: '海关备案',
    tone: 'default',
    authority: '海关总署',
  },
  customs_credit: {
    key: 'customs_credit',
    label: '海关企业信用等级',
    short: '海关信用',
    tone: 'default',
    authority: '海关总署',
  },
  patent: {
    key: 'patent',
    label: '专利公布公告',
    short: '专利',
    tone: 'info',
    authority: '国家知识产权局',
  },
  software_copyright: {
    key: 'software_copyright',
    label: '软件著作权',
    short: '软件著作权',
    tone: 'default',
    authority: '中国版权保护中心',
  },
  enterprise_credit: {
    key: 'enterprise_credit',
    label: '企业基础信用信息',
    short: '企业信用',
    tone: 'info',
    authority: '国家企业信用信息公示系统',
  },
}

/** 当前已接入的类别。多源落地时只需在这里追加，未列出的类别自动显示「未接入」。 */
export const IMPLEMENTED_CATEGORIES: string[] = ['icp_beian']

const FALLBACK: CategoryMeta = {
  key: 'unknown',
  label: '未知类别',
  short: '未知',
  tone: 'default',
  authority: '—',
}

export function categoryMeta(key: string | null | undefined): CategoryMeta {
  if (!key) return FALLBACK
  const meta = CATEGORY_META[key]
  if (meta) return meta
  // 后端出现新类别时不崩，直接展示原始 key
  return { ...FALLBACK, key, label: key, short: key }
}

export function categoryLabel(key: string | null | undefined): string {
  return categoryMeta(key).label
}

/** 矩阵行顺序：已知类别按 CATEGORY_ORDER，未知类别追加在后 */
export function sortCategories(keys: string[]): string[] {
  const known = CATEGORY_ORDER.filter((key) => keys.includes(key))
  const unknown = keys.filter((key) => !CATEGORY_ORDER.includes(key)).sort()
  return [...known, ...unknown]
}
