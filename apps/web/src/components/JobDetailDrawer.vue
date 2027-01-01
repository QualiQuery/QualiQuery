<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import {
  NButton,
  NDescriptions,
  NDescriptionsItem,
  NDrawer,
  NDrawerContent,
  NSpin,
  NTag,
  useMessage,
} from 'naive-ui'
import AppIcon from './AppIcon.vue'

import { RefreshOutline } from '@vicons/ionicons5'

import type { Job } from '@/api/types'
import { useJobsStore } from '@/stores/jobs'
import { useSourcesStore } from '@/stores/sources'
import { formatDateTime, formatDuration, jobDuration } from '@/utils/datetime'
import { targetKindLabel } from '@/utils/detect'
import { errorKindMeta, jobStateMeta, sourceStatus, queryModeLabel } from '@/utils/errors'

import EmptyState from './EmptyState.vue'

/** 作业详情：per-source 状态、耗时、结构化错误分类、失败源一键重试。 */
const props = defineProps<{
  show: boolean
  jobId: string | null
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'retried', jobId: string): void
}>()

const jobs = useJobsStore()
const sources = useSourcesStore()
const message = useMessage()

const job = ref<Job | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const retrying = ref(false)

const liveEntry = computed(() => jobs.liveJob(props.jobId))
const perSource = computed(() => liveEntry.value?.perSource ?? job.value?.per_source ?? {})
const jobState = computed(() => liveEntry.value?.state ?? job.value?.state ?? 'queued')
const stateMeta = computed(() => jobStateMeta(jobState.value))
const target = computed(() => liveEntry.value?.target ?? job.value?.target ?? null)
const mode = computed(() => liveEntry.value?.mode ?? job.value?.mode ?? '')
const createdAt = computed(() => liveEntry.value?.createdAt ?? job.value?.created_at ?? null)
const finishedAt = computed(() => liveEntry.value?.finishedAt ?? job.value?.finished_at ?? null)
const totalRecords = computed(() => liveEntry.value?.recordsReady ? liveEntry.value.records.length : job.value?.count ?? job.value?.records?.length ?? 0)

const sourceRows = computed(() =>
  Object.entries(perSource.value).map(([sourceId, status]) => ({
    sourceId,
    status,
    label: sources.label(sourceId),
    state: sourceStatus(status),
    errorMeta: status.error ? errorKindMeta(status.error.kind) : null,
  })),
)

const failedIds = computed(() =>
  Object.entries(perSource.value)
    .filter(([, status]) => status.state === 'failed')
    .map(([sourceId]) => sourceId),
)

watch(
  () => [props.show, props.jobId] as const,
  async ([show, id]) => {
    if (!show || !id) return
    loading.value = true
    error.value = null
    job.value = null
    try {
      const current = await jobs.openJob(id)
      if (props.jobId !== id || !props.show) return
      job.value = current
      if (!job.value && !liveEntry.value) {
        error.value = '读取作业失败：作业可能已被清理'
      }
    } finally {
      if (props.jobId === id) loading.value = false
    }
  },
  { immediate: true },
)

async function handleRetry(): Promise<void> {
  if (!props.jobId || failedIds.value.length === 0) return
  retrying.value = true
  try {
    // 断点重试走后端端点：由后端按原作业的 per_source 决定重试谁，前端不重建 QueryRequest
    const result = await jobs.retryFailed(props.jobId)
    if (result.retried.length === 0) {
      message.info('后端判定该作业没有需要重试的失败源')
      return
    }
    message.success(`已重新发起 ${result.retried.length} 个失败源的查询`)
    emit('retried', result.jobId)
    emit('update:show', false)
  } catch (cause) {
    message.error(cause instanceof Error ? cause.message : '重试失败')
  } finally {
    retrying.value = false
  }
}
</script>

<template>
  <n-drawer :show="show" width="min(640px, 100vw)" placement="right" @update:show="emit('update:show', $event)">
    <n-drawer-content title="作业详情" closable :native-scrollbar="false">
      <n-spin :show="loading">
        <div class="qq-job-detail">
          <div v-if="error" class="qq-job-error">{{ error }}</div>

          <template v-if="target">
            <div class="qq-job-head">
              <div class="qq-job-target qq-mono">{{ target.value }}</div>
              <div class="qq-row" style="gap: 8px">
                <n-tag size="small" :bordered="false" type="info">{{ targetKindLabel(target.kind) }}</n-tag>
                <n-tag size="small" :bordered="false" :type="stateMeta.tone">{{ stateMeta.label }}</n-tag>
                <n-tag v-if="job?.mode" size="small" :bordered="false">{{ queryModeLabel(mode) }}</n-tag>
              </div>
            </div>

            <n-descriptions :column="2" size="small" bordered label-placement="top">
              <n-descriptions-item label="作业 ID">
                <span class="qq-mono">{{ jobId }}</span>
              </n-descriptions-item>
              <n-descriptions-item label="查询模式">{{ queryModeLabel(mode) }}</n-descriptions-item>
              <n-descriptions-item label="创建时间">{{ formatDateTime(createdAt) }}</n-descriptions-item>
              <n-descriptions-item label="总耗时">{{ jobDuration(createdAt, finishedAt) }}</n-descriptions-item>
              <n-descriptions-item label="计划源数">{{ sourceRows.length }}</n-descriptions-item>
              <n-descriptions-item label="结果记录">{{ totalRecords }} 条</n-descriptions-item>
            </n-descriptions>

            <div class="qq-section-title qq-per-title">每源状态</div>
            <div
              v-for="row in sourceRows"
              :key="row.sourceId"
              class="qq-per-source"
              :class="{ 'is-failed': row.status.state === 'failed' }"
            >
              <div class="qq-per-source-main">
                <div class="qq-per-source-name">
                  <span>{{ row.label }}</span>
                  <span class="qq-mono qq-soft">{{ row.sourceId }}</span>
                </div>
                <div class="qq-row" style="gap: 8px">
                  <n-tag size="tiny" :bordered="false" :type="row.state.tone">{{ row.state.label }}</n-tag>
                  <span class="qq-small qq-soft">
                    <template v-if="row.status.attempt > 0">尝试 {{ row.status.attempt }} 次 · </template>
                    {{ formatDuration(row.status.ms) }} · {{ row.status.records }} 条记录
                  </span>
                </div>
              </div>
              <p v-if="row.status.hint" class="qq-small">{{ row.status.hint }}</p>
              <div v-if="row.status.error" class="qq-per-source-error">
                <div class="qq-error-line">
                  <span>{{ row.errorMeta?.label }}</span>
                  <span class="qq-mono qq-soft">{{ row.status.error.kind }}</span>
                </div>
                <div class="qq-small qq-muted">{{ row.status.error.message }}</div>
                <div v-if="row.errorMeta" class="qq-small qq-soft">{{ row.errorMeta.hint }}</div>
              </div>
            </div>

            <empty-state v-if="sourceRows.length === 0" description="该作业没有源状态" size="small" />
          </template>

          <empty-state v-else-if="!loading" description="作业不存在或已被清理" />
        </div>
      </n-spin>

      <template #footer>
        <div class="qq-drawer-foot">
          <span class="qq-small qq-soft">
            {{ failedIds.length ? `${failedIds.length} 个源失败，可单独重试` : stateMeta.label }}
          </span>
          <div class="qq-row" style="gap: 8px">
            <n-button @click="emit('update:show', false)">关闭</n-button>
            <n-button
              type="primary"
              secondary
              :disabled="failedIds.length === 0 || !jobId"
              :loading="retrying"
              @click="handleRetry"
            >
              <template #icon>
                <app-icon :icon="RefreshOutline" />
              </template>
              重试失败源
            </n-button>
          </div>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.qq-job-detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.qq-job-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.qq-job-target {
  font-size: 15px;
  font-weight: 600;
  word-break: break-all;
}

.qq-job-error {
  padding: 10px 12px;
  border-radius: var(--qq-radius-sm);
  border: 1px solid color-mix(in srgb, var(--qq-danger) 32%, transparent);
  background: color-mix(in srgb, var(--qq-danger) 10%, transparent);
  color: var(--qq-danger);
  font-size: 12.5px;
}

.qq-per-title {
  margin-top: 4px;
}

.qq-per-source {
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qq-per-source.is-failed {
  border-color: color-mix(in srgb, var(--qq-danger) 30%, transparent);
}

.qq-per-source-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.qq-per-source-name {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 13px;
  font-weight: 500;
}

.qq-per-source-error {
  border-top: 1px dashed var(--qq-border);
  padding-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.qq-error-line {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--qq-danger);
}

.qq-drawer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  flex-wrap: wrap;
}
.qq-job-detail { overflow-wrap: anywhere; }
.qq-per-source-main, .qq-drawer-foot { flex-wrap: wrap; }
</style>
