<script setup lang="ts">
import { computed, type Component } from 'vue'

import { NIcon } from 'naive-ui'

/**
 * 全站唯一的图标入口。
 *
 * 约定：图标一律来自 `@vicons/ionicons5`，通过这个组件包一层 NIcon，
 * 统一 size / color 语义。页面里不要出现裸 `<svg>`、emoji 或文本符号当图标。
 *
 * `tone` 走设计令牌（var(--qq-*)），`color` 留给极少数需要具体色值的场景。
 */
const props = withDefaults(
  defineProps<{
    icon: Component
    size?: number | string
    /** 语义色：跟随设计令牌，不写死色值 */
    tone?: 'inherit' | 'primary' | 'accent' | 'info' | 'success' | 'warning' | 'danger' | 'muted' | 'soft'
    /** 直接给色值（默认不用；页面里应优先用 tone） */
    color?: string
    title?: string
  }>(),
  { size: 18, tone: 'inherit' },
)

const TONE_COLOR: Record<string, string> = {
  primary: 'var(--qq-primary)',
  accent: 'var(--qq-accent)',
  info: 'var(--qq-info)',
  success: 'var(--qq-success)',
  warning: 'var(--qq-warning)',
  danger: 'var(--qq-danger)',
  muted: 'var(--qq-text-dim)',
  soft: 'var(--qq-text-soft)',
}

const resolvedColor = computed(() => props.color ?? TONE_COLOR[props.tone])
</script>

<template>
  <n-icon :component="icon" :size="size" :color="resolvedColor" :title="title" />
</template>
