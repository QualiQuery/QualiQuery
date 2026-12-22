/**
 * 字段的渲染归类：一行只决定「这个键交给谁渲染」。
 *
 * - scalar：普通标量（布尔 / 数字 / 字符串 / 字符串数组）→ ConfigField 占一格
 * - wide：复选组（值仍是字符串数组，但 8 个选项横排）→ ConfigField 占整行
 * - object：嵌套对象 → SettingsObjectBlock（整宽小节）
 * - rows：对象数组（账号表）→ SettingsRowsEditor（整宽小节）
 *
 * 空数组需要按路径判断：`prohibit_suffix: []` 是字符串数组（动态标签），
 * `users: []` 是对象数组（行编辑器），只看值分不出来。
 */
import type { ConfigValue } from '@/api/types'
import { CHECKBOX_GROUPS } from '@/utils/config'

export type FieldKind = 'scalar' | 'wide' | 'object' | 'rows'

/** 已知「值可能是空数组」的对象数组路径 */
const OBJECT_ARRAY_PATHS = new Set(['auth.users'])

function isPlainObject(value: unknown): value is Record<string, ConfigValue> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

export function classifyField(path: string, value: ConfigValue): FieldKind {
  if (isPlainObject(value)) return 'object'
  if (Array.isArray(value)) {
    if (CHECKBOX_GROUPS[path]) return 'wide'
    if (value.length > 0 && value.every((item) => isPlainObject(item))) return 'rows'
    if (value.length === 0 && OBJECT_ARRAY_PATHS.has(path)) return 'rows'
    return 'scalar'
  }
  return 'scalar'
}
