<script setup lang="ts">
import { NEmpty } from 'naive-ui'

withDefaults(
  defineProps<{
    description?: string
    size?: 'small' | 'medium' | 'large'
  }>(),
  { description: '暂无数据', size: 'medium' },
)
</script>

<template>
  <div class="qq-empty">
    <n-empty :description="description" :size="size">
      <template #extra>
        <slot name="action" />
      </template>
    </n-empty>
  </div>
</template>

<style scoped>
.qq-empty {
  padding: 30px 12px;
}
</style>
