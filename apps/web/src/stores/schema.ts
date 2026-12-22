import { computed, ref } from 'vue'

import { defineStore } from 'pinia'

import { schemaApi } from '@/api'
import type { SchemaCategory, SchemaColumn } from '@/api/types'
import { BUILTIN_SCHEMA, GENERIC_COLUMNS } from '@/schema/builtin'
import { categoryMeta } from '@/utils/category'

/**
 * 后端 enum 缺值时用内置码表补齐（只补缺失的 key，后端给了的永远优先）。
 *
 * 实例：`algorithm.payload.algType` 的 enum 里缺 `SORTING_CURATION` / `RETRIEVAL_FILTER`，
 * 表格会直接显示英文码值。这是同一套业务映射的补全，不是另发明一套。
 */
function mergeColumns(remoteColumns: SchemaColumn[], builtinColumns?: SchemaColumn[]): SchemaColumn[] {
  if (!builtinColumns?.length) return remoteColumns
  return remoteColumns.map((column) => {
    const base = builtinColumns.find((item) => item.key === column.key)
    if (!base?.enum || !column.enum) return column
    const missing = Object.entries(base.enum).filter(([code]) => !(code in column.enum!))
    if (!missing.length) return column
    return { ...column, enum: { ...base.enum, ...column.enum } }
  })
}

function mergeCategory(category: SchemaCategory, builtin: SchemaCategory | undefined): SchemaCategory {
  const merged: SchemaCategory = { ...category, columns: mergeColumns(category.columns, builtin?.columns) }
  if (category.variants) {
    const variants: Record<string, { columns: SchemaColumn[] }> = {}
    for (const [sourceId, variant] of Object.entries(category.variants)) {
      variants[sourceId] = {
        columns: mergeColumns(variant.columns, builtin?.variants?.[sourceId]?.columns),
      }
    }
    merged.variants = variants
  }
  return merged
}

/**
 * 列定义（`GET /api/schema`）的共享状态。
 *
 * 三级消费：
 * 1. 后端给了该类别的列 → 完全按后端渲染（唯一真源）；
 * 2. 后端没给 / 接口还没上线 → 用 src/schema/builtin.ts 的等价内置定义；
 * 3. 连内置都没有的类别 → 通用列（对象 / 编号 / 状态 / 发证机构 / 签发日期）。
 *
 * 只要 `degraded` 为真，结果区顶部就提示「列定义未加载，使用通用视图」，
 * 不假装列定义是后端给的。
 */
export const useSchemaStore = defineStore('schema', () => {
  /** 后端返回的列定义（可能为空对象） */
  const remote = ref<Record<string, SchemaCategory>>({})
  const loading = ref(false)
  const loaded = ref(false)
  const error = ref<string | null>(null)

  /** 本次列定义是否真的来自后端 */
  const fromRemote = computed(() => Object.keys(remote.value).length > 0)
  /** 列定义未加载：接口 404 / 超时 / 空对象都算 */
  const degraded = computed(() => loaded.value && !fromRemote.value)

  /** 后端定义（补齐 enum）+ 内置定义补位的合并结果，供 categoryFor 用 */
  const mergedSchema = computed<Record<string, SchemaCategory>>(() => {
    const out: Record<string, SchemaCategory> = { ...BUILTIN_SCHEMA }
    for (const [category, spec] of Object.entries(remote.value)) {
      out[category] = mergeCategory(spec, BUILTIN_SCHEMA[category])
    }
    return out
  })

  /** 后端定义优先，内置定义补位；返回 null 表示这个类别完全没有定义 */
  function categoryFor(category: string | null | undefined): SchemaCategory | null {
    if (!category) return null
    const spec = mergedSchema.value[category]
    // 空壳（只有 label 没有列）不算数，返回 null 让调用方走通用列
    if (!spec || (!spec.columns?.length && !spec.variants)) return null
    return spec
  }

  /**
   * 同一类别不同数据源的字段名完全不同（例如工信部实时接口 vs 重庆行政许可），
   * 选列规则：`variants[source_id].columns` 优先，没有才回落类别默认列。
   */
  function variantOf(
    category: string | null | undefined,
    sourceId: string | null | undefined,
  ): SchemaColumn[] | null {
    if (!category || !sourceId) return null
    const columns = categoryFor(category)?.variants?.[sourceId]?.columns
    return columns && columns.length ? columns : null
  }

  /** 表格真正要用的列：source 变体 → 类别默认列 → 通用列 */
  function columnsFor(category: string | null | undefined, sourceId?: string | null): SchemaColumn[] {
    const variant = variantOf(category, sourceId)
    if (variant) return variant
    const spec = categoryFor(category)
    if (spec && spec.columns?.length) return spec.columns
    return GENERIC_COLUMNS
  }

  /**
   * 变体标识：命中了哪个 source 变体（没命中返回空串）。
   * 表格拿它区分「同类别但字段名不同」的行，避免把两套列塞进同一张表。
   */
  function variantKey(category: string | null | undefined, sourceId: string | null | undefined): string {
    return variantOf(category, sourceId) ? String(sourceId) : ''
  }

  /** 该类别有没有专属列定义（没有 = 走通用列，分组标题也该体现差异） */
  function hasCategorySpec(category: string | null | undefined, sourceId?: string | null): boolean {
    if (!category) return false
    if (variantOf(category, sourceId)) return true
    return Boolean(categoryFor(category)?.columns?.length)
  }

  /** 分组小标题：列定义里的中文名 → 类别元数据 → 原始 key */
  function labelFor(category: string | null | undefined): string {
    const spec = categoryFor(category)
    if (spec?.label) return spec.label
    return categoryMeta(category).label
  }

  async function load(force = false): Promise<void> {
    if (loading.value) return
    if (loaded.value && !force) return
    loading.value = true
    error.value = null
    try {
      const response = await schemaApi.get()
      remote.value = response?.categories ?? {}
      loaded.value = true
    } catch (cause) {
      // 接口没上线（404）/ 超时都不该炸页面：退回内置定义并亮出降级提示
      remote.value = {}
      error.value = cause instanceof Error ? cause.message : '读取列定义失败'
      loaded.value = true
    } finally {
      loading.value = false
    }
  }

  /** 直接命结果页时也要有列定义：没有就先拉一次 */
  async function ensureLoaded(): Promise<void> {
    if (loaded.value) return
    await load()
  }

  return {
    remote,
    loading,
    loaded,
    error,
    fromRemote,
    degraded,
    categoryFor,
    variantOf,
    variantKey,
    columnsFor,
    hasCategorySpec,
    labelFor,
    load,
    ensureLoaded,
  }
})
