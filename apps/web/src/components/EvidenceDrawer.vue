<script setup lang="ts">
import { computed } from 'vue'

import { NDrawer, NDrawerContent, NTag } from 'naive-ui'

import type { LicenseRecordWithRaw } from '@/api/types'
import { useSourcesStore } from '@/stores/sources'
import { categoryMeta } from '@/utils/category'
import { formatDateTime } from '@/utils/datetime'
import { confidenceLabel, confidenceTone, recordStatusTone, statusText } from '@/utils/format'

import CategoryTag from './CategoryTag.vue'
import EmptyState from './EmptyState.vue'
import RecordFields from './RecordFields.vue'

/**
 * 单条证据抽屉：把“什么时候、从哪个源、看到什么”讲清楚，
 * 正文交给 RecordFields（逐字段表 + 可折叠 JSON）。
 */
const props = withDefaults(
  defineProps<{
    show: boolean
    record: LicenseRecordWithRaw | null
    title?: string
  }>(),
  { title: '查看全部字段' },
)

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
}>()

const sources = useSourcesStore()
const meta = computed(() => categoryMeta(props.record?.category))
const sourceLabel = computed(() => sources.label(props.record?.source_id ?? ''))
</script>

<template>
  <n-drawer :show="show" :width="540" placement="right" @update:show="emit('update:show', $event)">
    <n-drawer-content :title="title" closable :native-scrollbar="false">
      <template v-if="record">
        <div class="qq-evidence-summary">
          <div class="qq-row" style="gap: 8px">
            <category-tag :category="record.category" />
            <n-tag size="small" :bordered="false" :type="recordStatusTone(record.status)">
              {{ statusText(record.status) }}
            </n-tag>
            <n-tag size="small" :bordered="false" :type="confidenceTone(record.confidence)">
              {{ confidenceLabel(record.confidence) }} · {{ record.confidence.toFixed(2) }}
            </n-tag>
            <n-tag v-if="record.cached" size="small" :bordered="false" type="warning">缓存记录</n-tag>
          </div>
          <p class="qq-small qq-muted">
            该记录由 <b>{{ sourceLabel }}</b> 于 {{ formatDateTime(record.observed_at) }} 观测到{{
              record.cached ? '（本次未回源，来自本地缓存）' : '（本次实时回源）'
            }}。类别：{{ meta.label }}，主管机构：{{ meta.authority }}。
          </p>
        </div>

        <record-fields :record="record" :summary="false" />
      </template>

      <empty-state v-else description="没有选中的记录" />
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.qq-evidence-summary {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  margin-bottom: 16px;
}

.qq-evidence-summary p {
  margin: 0;
  line-height: 1.7;
}
</style>
