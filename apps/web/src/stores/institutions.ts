import { computed, ref } from 'vue'

import { defineStore } from 'pinia'

import { ApiError, institutionsApi } from '@/api'
import type { Institution, InstitutionChannel } from '@/api/types'

/**
 * 机构目录共享状态（速查入口的信息架构来源）。
 *
 * 与 sources store 的关系：机构目录回答「用户先去哪儿查」，
 * sources store 回答「这个源现在活不活」。两者用 source_id 对齐，
 * 但互不依赖——机构目录挂了不影响工作台，反之亦然。
 */
export const useInstitutionsStore = defineStore('institutions', () => {
  const items = ref<Institution[]>([])
  const loading = ref(false)
  const loaded = ref(false)
  const error = ref<string | null>(null)

  const byId = computed<Record<string, Institution>>(() => {
    const map: Record<string, Institution> = {}
    for (const item of items.value) map[item.id] = item
    return map
  })

  const availableItems = computed(() => items.value.filter((item) => item.available))
  const pendingItems = computed(() => items.value.filter((item) => !item.available))

  /** 全部口径数 / 可用口径数，用于首屏的那行统计 */
  const channelStats = computed(() => {
    let total = 0
    let available = 0
    for (const item of items.value) {
      for (const channel of item.channels ?? []) {
        total += 1
        if (channel.available && item.available) available += 1
      }
    }
    return { total, available }
  })

  function find(institutionId: string | null | undefined): Institution | null {
    if (!institutionId) return null
    return byId.value[institutionId] ?? null
  }

  function channelOf(
    institutionId: string | null | undefined,
    channelId: string | null | undefined,
  ): InstitutionChannel | null {
    const institution = find(institutionId)
    if (!institution || !channelId) return null
    return institution.channels.find((channel) => channel.id === channelId) ?? null
  }

  /** 默认口径 = 第一个 available 的；全不可用时退回第一个，让页面还能展示说明 */
  function defaultChannel(institution: Institution | null | undefined): InstitutionChannel | null {
    if (!institution || !institution.channels?.length) return null
    return institution.channels.find((channel) => channel.available) ?? institution.channels[0] ?? null
  }

  async function load(force = false): Promise<void> {
    if (loading.value) return
    if (loaded.value && !force) return
    loading.value = true
    error.value = null
    try {
      const response = await institutionsApi.list()
      items.value = response.items ?? []
      loaded.value = true
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : '读取机构目录失败'
    } finally {
      loading.value = false
    }
  }

  /** 详情页直接命中 URL 时：没有目录就先拉一次 */
  async function ensureLoaded(): Promise<void> {
    if (loaded.value) return
    await load()
  }

  return {
    items,
    loading,
    loaded,
    error,
    byId,
    availableItems,
    pendingItems,
    channelStats,
    find,
    channelOf,
    defaultChannel,
    load,
    ensureLoaded,
  }
})
