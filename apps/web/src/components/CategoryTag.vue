<script setup lang="ts">
import { computed } from 'vue'

import { NTag } from 'naive-ui'

import { categoryMeta } from '@/utils/category'

/**
 * 类别标签：中文名 + 颜色唯一来源是 utils/category.ts。
 * 未来新增类别只需改那一张表，所有页面自动生效。
 */
const props = withDefaults(
  defineProps<{
    category: string | null | undefined
    size?: 'tiny' | 'small' | 'medium'
    short?: boolean
    bordered?: boolean
  }>(),
  { size: 'small', short: false, bordered: false },
)

const meta = computed(() => categoryMeta(props.category))
const text = computed(() => (props.short ? meta.value.short : meta.value.label))
</script>

<template>
  <n-tag :type="meta.tone" :size="size" :bordered="bordered" :title="meta.label">
    {{ text }}
  </n-tag>
</template>
