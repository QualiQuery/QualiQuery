/**
 * 列定义：`GET /api/schema`。
 *
 * 表格的形状（有哪些列、哪列换行、码值怎么翻译）由后端按资质类别下发，
 * 前端不做「类别 → 列」的硬编码。后端没上线时 stores/schema 会退回
 * src/schema/builtin.ts 里的内置定义，页面提示「列定义未加载，使用通用视图」。
 */
import { http } from './client'
import type { SchemaResponse } from './types'

export const schemaApi = {
  get: () => http.get<SchemaResponse>('/api/schema', { timeoutMs: 12_000 }),
}
