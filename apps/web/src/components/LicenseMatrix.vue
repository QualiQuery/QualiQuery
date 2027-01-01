<script setup lang="ts">
import { computed, ref } from 'vue'

import { NButton, NTag, NTooltip } from 'naive-ui'

import { ChevronDownOutline, ChevronForwardOutline, OpenOutline } from '@vicons/ionicons5'

import type { LicenseRecordWithRaw } from '@/api/types'
import { useSourcesStore } from '@/stores/sources'
import { CATEGORY_ORDER, IMPLEMENTED_CATEGORIES, categoryMeta, sortCategories } from '@/utils/category'
import { formatDateTime } from '@/utils/datetime'
import { confidenceLabel, confidenceTone, recordStatusTone, statusText, supportedStatus } from '@/utils/format'

import CategoryTag from './CategoryTag.vue'
import EmptyState from './EmptyState.vue'
import EvidenceDrawer from './EvidenceDrawer.vue'
import AppIcon from './AppIcon.vue'

/**
 * 资质矩阵：行 = 资质类别，列 = 状态 / 编号 / 有效期 / 来源 / 观测时间。
 *
 * 三态行是给未来多源留的位置：
 * - 有记录：展示字段 + 行展开看证据摘要；
 * - 已接入但无记录：显示「无记录」（负证据，也有价值）；
 * - 未接入：灰色「未接入」占位，不可展开。
 * 判断「已接入」的事实来源是数据源声明的 categories，不是写死的清单。
 */
const props = withDefaults(
  defineProps<{
    records: LicenseRecordWithRaw[]
    missingCategories?: string[]
    coveredCategories?: string[]
    loading?: boolean
  }>(),
  { missingCategories: () => [], coveredCategories: () => [], loading: false },
)

interface MatrixRow {
  category: string
  label: string
  records: LicenseRecordWithRaw[]
  state: 'present' | 'no-record' | 'not-covered'
  sourceLabels: string[]
}

const sources = useSourcesStore()
const expanded = ref<Record<string, boolean>>({})
const drawerShow = ref(false)
const activeRecord = ref<LicenseRecordWithRaw | null>(null)

const rows = computed<MatrixRow[]>(() => {
  const grouped = new Map<string, LicenseRecordWithRaw[]>()
  for (const record of props.records) {
    const list = grouped.get(record.category) ?? []
    list.push(record)
    grouped.set(record.category, list)
  }

  const covered = new Set<string>([...IMPLEMENTED_CATEGORIES, ...props.coveredCategories])
  for (const record of props.records) covered.add(record.category)
  // missing_categories 是「已检查但没命中」，不是「已接入」的依据：
  // 只有被某个源声明覆盖的类别才显示「无记录」，否则仍是「未接入」占位。
  const missing = new Set(props.missingCategories)

  const keys = sortCategories([
    ...new Set([...CATEGORY_ORDER, ...grouped.keys(), ...covered, ...missing]),
  ])

  return keys.map((category) => {
    const list = grouped.get(category) ?? []
    const meta = categoryMeta(category)
    const state: MatrixRow['state'] = list.length > 0 ? 'present' : covered.has(category) ? 'no-record' : 'not-covered'
    return {
      category,
      label: meta.label,
      records: list,
      state,
      sourceLabels: sources.items.filter((item) => item.categories.includes(category)).map((item) => item.label),
    }
  })
})

const summary = computed(() => {
  const covered = rows.value.filter((row) => row.state !== 'not-covered').length
  const present = rows.value.filter((row) => row.state === 'present').length
  return { covered, present, total: rows.value.length }
})

function toggle(category: string): void {
  expanded.value[category] = !expanded.value[category]
}

function sourceLabel(sourceId: string): string {
  return sources.label(sourceId)
}

function openEvidence(record: LicenseRecordWithRaw): void {
  activeRecord.value = record
  drawerShow.value = true
}

function licenseText(row: MatrixRow): string {
  const numbers = [...new Set(row.records.map((record) => record.license_no).filter(Boolean))]
  return numbers.length ? numbers.join(' / ') : '—'
}

function validityText(row: MatrixRow): string {
  const record = row.records[0]
  if (!record) return '—'
  if (record.expires_at) return `${formatDateTime(record.issued_at)} ~ ${formatDateTime(record.expires_at)}`
  return record.issued_at ? `自 ${formatDateTime(record.issued_at)} 起` : '长期 / 未知'
}

function rowStatusMeta(row: MatrixRow): { text: string; tone: 'default' | 'info' | 'success' | 'warning' | 'error' } {
  if (row.state === 'not-covered') {
    return { text: '未接入', tone: 'default' }
  }
  if (row.state === 'no-record') {
    return { text: '暂无记录', tone: 'default' }
  }
  const statuses = new Set(row.records.map(supportedStatus))
  if (statuses.size > 1) return { text: '多种状态', tone: 'warning' }
  const status = [...statuses][0] ?? 'unknown'
  return { text: statusText(status), tone: recordStatusTone(status) }
}
</script>

<template>
  <div class="qq-matrix-wrap">
    <div class="qq-matrix-head">
      <div class="qq-section-title">
        资质矩阵
        <n-tag size="tiny" :bordered="false" type="primary">{{ summary.present }} 类命中</n-tag>
        <span class="qq-small qq-soft">已接入 {{ summary.covered }} / {{ summary.total }} 类</span>
      </div>
      <span class="qq-small qq-soft">点击行首箭头展开证据摘要</span>
    </div>

    <div v-if="loading" class="qq-matrix-loading">
      <div v-for="index in 6" :key="index" class="qq-skeleton-row" />
    </div>

    <table v-else class="qq-matrix">
      <thead>
        <tr>
          <th class="qq-col-expand" aria-label="展开" />
          <th>资质类别</th>
          <th class="qq-col-status">状态</th>
          <th>编号</th>
          <th class="qq-col-validity">有效期</th>
          <th class="qq-col-source">来源</th>
          <th class="qq-col-observed">观测时间</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="row in rows" :key="row.category">
          <tr class="qq-matrix-row" :class="{ 'is-open': expanded[row.category], 'is-empty': row.state !== 'present' }">
            <td class="qq-col-expand">
              <button
                v-if="row.state === 'present'"
                class="qq-matrix-toggle"
                type="button"
                :aria-label="expanded[row.category] ? '收起证据' : '展开证据'"
                @click="toggle(row.category)"
              >
                <app-icon :icon="expanded[row.category] ? ChevronDownOutline : ChevronForwardOutline" :size="14" />
              </button>
              <span v-else class="qq-matrix-toggle is-disabled" aria-hidden="true">·</span>
            </td>
            <td>
              <div class="qq-cat-cell">
                <category-tag :category="row.category" short />
                <span class="qq-cat-full">{{ row.label }}</span>
              </div>
            </td>
            <td class="qq-col-status">
              <n-tag size="tiny" :bordered="false" :type="rowStatusMeta(row).tone">
                {{ rowStatusMeta(row).text }}
              </n-tag>
            </td>
            <td>
              <span v-if="row.state === 'present'" class="qq-mono">{{ licenseText(row) }}</span>
              <span v-else-if="row.state === 'no-record'" class="qq-small qq-soft">本地未保存该类记录</span>
              <span v-else class="qq-small qq-soft">该类别尚未接入数据源</span>
            </td>
            <td class="qq-col-validity qq-small">{{ row.state === 'present' ? validityText(row) : '—' }}</td>
            <td class="qq-col-source qq-small">
              <template v-if="row.state === 'present'">
                <n-tooltip trigger="hover">
                  <template #trigger>
                    <span>{{ row.sourceLabels[0] ?? sourceLabel(row.records[0]?.source_id ?? '') }}</span>
                  </template>
                  <span>{{ sourceLabel(row.records[0]?.source_id ?? '') }}</span>
                </n-tooltip>
              </template>
              <template v-else-if="row.sourceLabels.length">
                <n-tooltip trigger="hover">
                  <template #trigger>
                    <span class="qq-soft">{{ row.sourceLabels.length }} 个源已覆盖</span>
                  </template>
                  <div v-for="label in row.sourceLabels" :key="label">{{ label }}</div>
                </n-tooltip>
              </template>
              <span v-else class="qq-soft">—</span>
            </td>
            <td class="qq-col-observed qq-small qq-soft">
              {{ row.state === 'present' ? formatDateTime(row.records[0]?.observed_at) : '—' }}
            </td>
          </tr>

          <tr v-if="expanded[row.category] && row.state === 'present'" class="qq-matrix-detail">
            <td colspan="7">
              <div class="qq-evidence-list">
                <div v-for="record in row.records" :key="record.id" class="qq-evidence-item">
                  <div class="qq-evidence-head">
                    <div class="qq-row" style="gap: 8px">
                      <n-tag size="tiny" :bordered="false" type="primary">{{ sourceLabel(record.source_id) }}</n-tag>
                      <n-tag v-if="record.cached" size="tiny" :bordered="false" type="warning">缓存 · {{ formatDateTime(record.observed_at) }}</n-tag>
                      <n-tag size="tiny" :bordered="false" :type="confidenceTone(record.confidence)">
                        置信度 {{ record.confidence.toFixed(2) }} · {{ confidenceLabel(record.confidence) }}
                      </n-tag>
                    </div>
                    <n-button text size="tiny" @click="openEvidence(record)">
                      查看证据
                      <template #icon>
                        <app-icon :icon="OpenOutline" />
                      </template>
                    </n-button>
                  </div>
                  <div class="qq-evidence-grid">
                    <div>证书编号：<b class="qq-mono">{{ record.license_no ?? '—' }}</b></div>
                    <div>覆盖对象：<b>{{ record.scope ?? '—' }}</b></div>
                    <div>发证机构：<b>{{ record.authority ?? '—' }}</b></div>
                    <div>状态：<b>{{ statusText(supportedStatus(record)) }}</b></div>
                    <div>签发：<b>{{ formatDateTime(record.issued_at) }}</b></div>
                    <div>观测：<b>{{ formatDateTime(record.observed_at) }}</b></div>
                  </div>
                </div>
              </div>
            </td>
          </tr>
        </template>
      </tbody>
    </table>

    <empty-state
      v-if="!loading && summary.present === 0"
      description="该主体尚未在任何已接入的数据源中命中资质记录"
      size="small"
    />

    <evidence-drawer v-model:show="drawerShow" :record="activeRecord" />
  </div>
</template>

<style scoped>
.qq-matrix-wrap {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.qq-matrix-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.qq-cat-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 200px;
}

.qq-cat-full {
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.qq-col-expand {
  width: 34px;
  padding-right: 0 !important;
}

.qq-col-status {
  width: 84px;
}

.qq-col-validity {
  width: 190px;
}

.qq-col-source {
  width: 180px;
}

.qq-col-observed {
  width: 130px;
}

.qq-matrix-toggle.is-disabled {
  border-color: transparent;
  cursor: default;
  color: var(--qq-text-soft);
}

.qq-matrix-loading {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 8px 0;
}

.qq-skeleton-row {
  height: 34px;
  border-radius: 8px;
  background: linear-gradient(90deg, var(--qq-surface-2) 25%, var(--qq-border) 37%, var(--qq-surface-2) 63%);
  background-size: 400% 100%;
  animation: qq-shimmer 1.4s ease infinite;
}

@keyframes qq-shimmer {
  0% {
    background-position: 100% 50%;
  }
  100% {
    background-position: 0 50%;
  }
}

@media (max-width: 1100px) {
  .qq-col-validity,
  .qq-col-observed {
    display: none;
  }
}
</style>
