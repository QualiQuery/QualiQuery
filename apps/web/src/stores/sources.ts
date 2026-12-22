import { computed, ref } from 'vue'

import { defineStore } from 'pinia'

import { ApiError, sourcesApi } from '@/api'
import type { Source } from '@/api/types'

/**
 * 数据源面板共享状态。
 *
 * 源的 `categories` 同时是「资质矩阵哪些类别算已接入」的唯一事实来源：
 * 未来接入新源，矩阵的「未接入」占位会自动消失，不需要改矩阵组件。
 */
export const useSourcesStore = defineStore('sources', () => {
  const items = ref<Source[]>([])
  const loading = ref(false)
  const loaded = ref(false)
  const error = ref<string | null>(null)

  const byId = computed<Record<string, Source>>(() => {
    const map: Record<string, Source> = {}
    for (const source of items.value) map[source.id] = source
    return map
  })

  /** 所有已接入类别（按源声明的 categories 取并集） */
  const coveredCategories = computed<string[]>(() => {
    const set = new Set<string>()
    for (const source of items.value) for (const category of source.categories) set.add(category)
    return [...set]
  })

  const lookupSources = computed(() => items.value.filter((source) => source.channel === 'lookup'))
  const indexSources = computed(() => items.value.filter((source) => source.channel === 'index'))

  /** 源的展示名；未加载时回落成 id，保证任何位置都不出现 undefined */
  function label(sourceId: string): string {
    return byId.value[sourceId]?.label ?? sourceId
  }

  function health(sourceId: string): Source['health'] | null {
    return byId.value[sourceId]?.health ?? null
  }

  async function load(force = false): Promise<void> {
    if (loading.value) return
    if (loaded.value && !force) return
    loading.value = true
    error.value = null
    try {
      const response = await sourcesApi.list()
      items.value = response.items ?? []
      loaded.value = true
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : '读取数据源失败'
    } finally {
      loading.value = false
    }
  }

  return {
    items,
    loading,
    loaded,
    error,
    byId,
    coveredCategories,
    lookupSources,
    indexSources,
    label,
    health,
    load,
  }
})
