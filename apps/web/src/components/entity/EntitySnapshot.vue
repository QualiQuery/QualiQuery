<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NAlert, NButton, NDrawer, NDrawerContent, NSelect, NTag } from 'naive-ui'
import type { EntityLookupResponse } from '@/api/types'
import { formatDateTime } from '@/utils/datetime'
import { statusText, supportedStatus } from '@/utils/format'
import type { IcpRowView } from '@/utils/icp'
import { entityApi } from './entityClient'
import { compareReports } from './compare'
import { buildGroups, buildOverview } from './grouping'
import { entityTitle } from './text'

const props = defineProps<{ result: EntityLookupResponse }>()
const emit = defineEmits<{ (event: 'close'): void; (event: 'inspect', row: IcpRowView): void }>()
const groups = computed(() => buildGroups(props.result))
const overview = computed(() => buildOverview(props.result))
const scopeKey = (keys?: string[]) => [...(keys ?? [])].sort().join(',')
const options = ref<{ label: string; value: string }[]>([])
const other = ref<EntityLookupResponse | null>(null)
const chosen = ref<string | null>(null)
const error = ref('')
const busy = ref(false)

onMounted(async () => {
  if (props.result.history_id == null) return
  busy.value = true
  try {
    const { items } = await entityApi.comparisons(props.result.history_id)
    options.value = items.map(item => ({
      label: formatDateTime(item.created_at) + ' · ' + item.result_count + ' 条 · #' + item.id,
      value: String(item.id),
    }))
  } catch {
    error.value = '无法读取对照列表，请检查历史是否已清理。'
  } finally {
    busy.value = false
  }
})

async function compare(id: string | null) {
  chosen.value = id
  other.value = null
  error.value = ''
  if (!id) return
  busy.value = true
  try {
    const report = await entityApi.snapshot(id)
    if (report.query !== props.result.query || scopeKey(report.filtered_categories) !== scopeKey(props.result.filtered_categories)
      || entityTitle(report) !== entityTitle(props.result) || report.resolved.uscc !== props.result.resolved.uscc) {
      error.value = '两份报告的查询词、范围或主体不一致，无法比较。'
      return
    }
    other.value = report
  } catch {
    error.value = '无法读取所选快照，请检查该记录是否仍然存在。'
  } finally {
    busy.value = false
  }
}

const comparison = computed(() => other.value ? compareReports(other.value, props.result) : null)
</script>

<template>
  <n-drawer show width="min(720px, 100vw)" @update:show="emit('close')">
    <n-drawer-content title="主体档案" closable :native-scrollbar="false">
      <h2>{{ entityTitle(result) }}</h2>
      <p class="qq-muted">观测报告 · {{ formatDateTime(result.generated_at) }}</p>
      <p>共 {{ overview.totalRecords }} 条记录，已核验有效 {{ overview.validCount }} 条，主体待核 {{ overview.unrelatedCount }} 条。</p>
      <section v-if="result.history_id != null">
        <h3>比较同一查询词和范围的近期快照</h3>
        <p v-if="!options.length && !error" class="qq-muted">{{ busy ? '正在检查本地快照…' : '暂无可比较的快照。下次按相同范围查询同一主体后，可在此查看变化。' }}</p>
        <n-select v-if="options.length" placeholder="选择对照时间" :options="options" :loading="busy" :disabled="busy"
          :value="chosen" clearable @update:value="compare" />
        <n-alert v-if="error" type="warning">{{ error }}</n-alert>
        <template v-if="comparison">
          <p>对照快照 → 当前报告。按来源、类别和证号比较，仅反映两次观测差异，不能据此认定新增或注销。</p>
          <p class="comparison-summary">可比较 {{ comparison.compared }} 个口径，发现 {{ comparison.changes.length }} 处差异。</p>
          <p v-for="(change, i) in comparison.changes" :key="i" class="comparison-change">
            <strong>{{ change.label }}</strong><br>{{ change.from }} → {{ change.to }}
          </p>
          <n-alert v-if="comparison.unavailable.length" type="warning" title="以下口径无法比较">
            <div v-for="(label, i) in comparison.unavailable" :key="i">{{ label }}</div>
          </n-alert>
        </template>
      </section>
      <section v-for="group in groups" :key="group.key">
        <h3>{{ group.institution }} · {{ group.recordsCount }} 条</h3>
        <div v-for="channel in group.channels" :key="channel.key">
          <div v-for="row in channel.rows" :key="row.key" class="line">
            <div>
              <strong>{{ channel.channel }} · {{ row.licenseNo || '未提供编号' }}</strong>
              <div class="qq-small qq-muted">{{ row.raw.scope }} · {{ row.sourceId }} · {{ formatDateTime(row.raw.observed_at) }}
                <span v-if="row.raw.snapshot_as_of"> · 名录截至 {{ row.raw.snapshot_as_of }}</span>
              </div>
            </div>
            <div class="actions">
              <n-tag v-if="row.raw.stale" size="small" type="warning">索引待刷新</n-tag>
              <n-tag v-if="!row.related" size="small" type="warning">主体待核</n-tag>
              <span class="basis">{{ row.raw.status_basis === 'source' ? '源站字段' : row.raw.status_basis === 'expiry' ? '按有效期推算' : '有效性未核验' }}</span>
              <span>{{ statusText(supportedStatus(row.raw)) }}</span>
              <n-button size="small" text type="primary" @click="emit('inspect', row)">证据</n-button>
            </div>
          </div>
        </div>
      </section>
      <p v-if="!groups.length">没有可展示的记录，详见报告中的覆盖与限制。</p>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
h2 { margin: 0; font-size: 19px; overflow-wrap: anywhere; }
h3 { font-size: 14px; margin: 0 0 12px; }
section { border-top: 1px solid var(--qq-border); padding-top: 16px; margin-top: 18px; }
.line, .actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.line { justify-content: space-between; padding: 8px 0; overflow-wrap: anywhere; }
.actions { font-size: 12px; }
.basis { color: var(--qq-text-soft); }
p { line-height: 1.7; overflow-wrap: anywhere; }
.comparison-change { padding-left: 12px; border-left: 3px solid var(--qq-border); }
</style>
