/**
 * Mock 列定义：`GET /api/schema`。
 *
 * 直接复用 src/schema/builtin.ts —— 它就是「后端契约在前端的等价副本」，
 * 这样 mock 下看到的表格形状与接真后端完全一致（含 variants），
 * 也保证内置兜底定义与 mock 不会各写一份而漂移。
 */
import type { SchemaCategory } from '@/api/types'
import { BUILTIN_SCHEMA } from '@/schema/builtin'

export function mockSchema(): { categories: Record<string, SchemaCategory> } {
  return { categories: JSON.parse(JSON.stringify(BUILTIN_SCHEMA)) as Record<string, SchemaCategory> }
}
