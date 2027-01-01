<script setup lang="ts">
import { computed } from 'vue'

import { NButton, NCollapse, NCollapseItem, NTag, useMessage } from 'naive-ui'

import { CopyOutline } from '@vicons/ionicons5'

import type { LicenseRecordWithRaw } from '@/api/types'
import { useSchemaStore } from '@/stores/schema'
import { useSourcesStore } from '@/stores/sources'
import { formatDateTime } from '@/utils/datetime'
import { copyText, recordStatusTone, statusText, supportedStatus } from '@/utils/format'
import { recordFieldRows } from '@/utils/resultColumns'
import { toTsv } from '@/utils/export'

import AppIcon from './AppIcon.vue'
import JsonBlock from './JsonBlock.vue'

/**
 * 「查看全部字段」的内容主体。
 *
 * 之前抽屉里只有一坨 JSON：能看不能用。现在拆成两层：
 * - 上面是**逐字段表**（键 / 值两列，每个值带复制按钮，payload 里的字段下钻一层）；
 * - 下面是**可折叠的完整 JSON**（默认收起），需要贴给别人的时候再展开。
 *
 * 抽屉由页面持有（速查页 / 工作台各自有 raw 视图），这里只负责内容。
 */
const props = withDefaults(
  defineProps<{
    record: LicenseRecordWithRaw
    /** 是否显示顶部的类别/状态/来源摘要行 */
    summary?: boolean
  }>(),
  { summary: true },
)

const message = useMessage()
const schema = useSchemaStore()
const sources = useSourcesStore()

const categoryLabel = computed(() => schema.labelFor(props.record.category))
const sourceLabel = computed(() => sources.label(props.record.source_id))
const rows = computed(() => recordFieldRows(props.record))

/**
 * 状态文案优先用**类别级词表**（`status_enum`），再回落到全局。
 * 因为网信办官方写「备案完成 / 备案注销」，工信部写「有效」，一个词表套所有类别会串味。
 */
const statusLabel = computed(() => {
  const enumMap = schema.categoryFor(props.record.category)?.status_enum
  const status = supportedStatus(props.record)
  return enumMap?.[status] || statusText(status)
})

async function copyValue(text: string): Promise<void> {
  if (!text) return
  const ok = await copyText(text)
  if (ok) message.success('已复制该字段值')
  else message.error('复制失败，请手动选中复制')
}

/** 一次复制整条记录的键值表，方便贴到工单 / 邮件里 */
async function copyAll(): Promise<void> {
  const body = rows.value.map((row) => [row.key, row.value])
  const ok = await copyText(toTsv([['字段', '值'], ...body]))
  if (ok) message.success(`已复制 ${rows.value.length} 个字段（TSV）`)
  else message.error('复制失败，请手动选中复制')
}
</script>

<template>
  <div class="qq-record-fields">
    <div v-if="summary" class="qq-rf-summary">
      <div class="qq-row" style="gap: 8px; flex-wrap: wrap">
        <n-tag size="small" :bordered="false" type="primary">{{ categoryLabel }}</n-tag>
        <n-tag size="small" :bordered="false" :type="recordStatusTone(supportedStatus(record))">
          {{ statusLabel }}
        </n-tag>
        <n-tag size="small" :bordered="false">来源：{{ sourceLabel }}</n-tag>
        <n-tag v-if="record.snapshot_as_of" size="small" :bordered="false">名录截至 {{ record.snapshot_as_of }}</n-tag>
        <n-tag v-if="record.stale" size="small" :bordered="false" type="warning">索引待刷新</n-tag>
        <n-tag v-else-if="record.cached" size="small" :bordered="false" type="warning">缓存记录</n-tag>
        <n-tag v-if="record.confidence !== undefined" size="small" :bordered="false">
          证据 {{ record.confidence.toFixed(2) }}
        </n-tag>
      </div>
      <p class="qq-small qq-soft qq-rf-note">
        观测时间 {{ formatDateTime(record.observed_at) }}；共 {{ rows.length }} 个字段（含 payload 下钻）。
      </p>
    </div>

    <div class="qq-rf-head">
      <span class="qq-rf-title">逐字段</span>
      <n-button size="tiny" quaternary @click="copyAll">
        <template #icon>
          <app-icon :icon="CopyOutline" :size="14" />
        </template>
        复制键值（TSV）
      </n-button>
    </div>

    <div class="qq-rf-table-wrap">
      <table class="qq-rf-table">
        <thead>
          <tr>
            <th class="qq-rf-key-col">字段</th>
            <th>值</th>
            <th class="qq-rf-copy-col" />
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.key" :class="{ 'is-nested': row.depth > 0 }">
            <td class="qq-rf-key">
              <span class="qq-mono" :title="row.key">{{ row.depth > 0 ? '↳ ' + row.label : row.label }}</span>
            </td>
            <td class="qq-rf-value">{{ row.value }}</td>
            <td class="qq-rf-copy">
              <n-button
                size="tiny"
                quaternary
                :disabled="!row.copy"
                title="复制该值"
                @click="copyValue(row.copy)"
              >
                <template #icon>
                  <app-icon :icon="CopyOutline" :size="13" />
                </template>
              </n-button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <n-collapse class="qq-rf-json" :default-expanded-names="[]">
      <n-collapse-item title="完整 JSON（折叠）" name="json">
        <json-block :value="record" label="复制 JSON" :max-height="420" />
      </n-collapse-item>
    </n-collapse>
  </div>
</template>

<style scoped>
.qq-record-fields {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.qq-rf-summary {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
}

.qq-rf-note {
  margin: 0;
  line-height: 1.6;
}

.qq-rf-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.qq-rf-title {
  font-size: 12.5px;
  font-weight: 600;
}

.qq-rf-table-wrap {
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  overflow: hidden;
}

.qq-rf-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12px;
  user-select: text;
}

.qq-rf-table th {
  text-align: left;
  font-weight: 500;
  font-size: 11px;
  color: var(--qq-text-dim);
  background: var(--qq-surface-2);
  padding: 7px 10px;
  border-bottom: 1px solid var(--qq-border);
}

.qq-rf-table td {
  padding: 7px 10px;
  border-bottom: 1px solid var(--qq-border);
  vertical-align: top;
  line-height: 1.55;
}

.qq-rf-table tbody tr:last-child td {
  border-bottom: none;
}

.qq-rf-key-col {
  width: 184px;
}

.qq-rf-copy-col {
  width: 44px;
}

.qq-rf-key {
  color: var(--qq-text-dim);
  word-break: break-all;
}

.qq-rf-value {
  color: var(--qq-text);
  word-break: break-word;
  overflow-wrap: anywhere;
  white-space: normal;
}

.qq-rf-table tr.is-nested .qq-rf-key {
  color: var(--qq-text-soft);
}

.qq-rf-table tr.is-nested {
  background: var(--qq-surface-2);
}

.qq-rf-copy {
  text-align: right;
}

.qq-rf-json :deep(.n-collapse-item__header-main) {
  font-size: 12.5px;
}
</style>
