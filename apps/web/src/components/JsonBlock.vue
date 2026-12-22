<script setup lang="ts">
import { computed } from 'vue'

import { NButton, useMessage } from 'naive-ui'

import { CopyOutline } from '@vicons/ionicons5'

import { copyText, prettyJson } from '@/utils/format'
import AppIcon from './AppIcon.vue'

const props = withDefaults(
  defineProps<{
    value: unknown
    label?: string
    maxHeight?: number
  }>(),
  { label: '复制', maxHeight: 420 },
)

const message = useMessage()
const text = computed(() => prettyJson(props.value) || '（空）')

async function handleCopy(): Promise<void> {
  const ok = await copyText(text.value)
  if (ok) message.success('已复制到剪贴板')
  else message.error('复制失败，请手动选中复制')
}
</script>

<template>
  <div class="qq-json">
    <div class="qq-json-head">
      <span class="qq-json-label qq-small qq-soft">原始字段</span>
      <n-button size="tiny" quaternary @click="handleCopy">
        <template #icon>
          <app-icon :icon="CopyOutline" />
        </template>
        {{ label }}
      </n-button>
    </div>
    <pre class="qq-pre" :style="{ maxHeight: `${maxHeight}px` }">{{ text }}</pre>
  </div>
</template>

<style scoped>
.qq-json {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.qq-json-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
