<script setup lang="ts">
import { computed } from 'vue'

import { NButton, NCard, NSpin, NTag } from 'naive-ui'

import { AlertCircleOutline, CheckmarkCircleOutline, RefreshOutline, TimeOutline } from '@vicons/ionicons5'

import type { PerSourceStatus, Source } from '@/api/types'
import { formatDuration } from '@/utils/datetime'
import { errorKindMeta, incomplete, sourceStatus } from '@/utils/errors'
import AppIcon from './AppIcon.vue'

/**
 * 单源进度卡。SSE 每回填一次状态，这张卡就更新一次：
 * 排队 / 运行 / 成功 / 缓存命中 / 失败（带可操作原因）。
 */
const props = defineProps<{
  sourceId: string
  status: PerSourceStatus | null
  source?: Source | null
  /** 用户主动重试中的源 */
  retrying?: boolean
}>()

const emit = defineEmits<{
  (event: 'retry', sourceId: string): void
}>()

const stateMeta = computed(() => sourceStatus(props.status))
const label = computed(() => props.source?.label ?? props.sourceId)
const errorMeta = computed(() => errorKindMeta(props.status?.error?.kind))
const isRunning = computed(() => props.status?.state === 'running')
const isQueued = computed(() => !props.status || props.status.state === 'queued')
const isFailed = computed(() => props.status?.state === 'failed')
const isOk = computed(() => props.status?.state === 'ok' || props.status?.state === 'cached')
</script>

<template>
  <n-card size="small" class="qq-source-card" :class="{ 'is-failed': isFailed, 'is-running': isRunning }">
    <div class="qq-source-head">
      <div class="qq-source-title">
        <span class="qq-source-name">{{ label }}</span>
        <span class="qq-source-id qq-mono">{{ sourceId }}</span>
      </div>
      <div class="qq-source-state">
        <n-spin v-if="isRunning" :size="13" />
        <n-tag :type="stateMeta.tone" size="small" :bordered="false">{{ stateMeta.label }}</n-tag>
      </div>
    </div>

    <div class="qq-source-meta qq-small qq-soft">
      <span>{{ source ? (source.channel === 'index' ? '索引通道' : '查询通道') : '—' }}</span>
      <span v-if="status && status.attempt > 0">尝试 {{ status.attempt }} 次</span>
      <span v-if="status && status.ms > 0">耗时 {{ formatDuration(status.ms) }}</span>
      <span v-if="status && !isQueued">{{ status.records }} 条记录</span>
    </div>

    <div v-if="isRunning" class="qq-source-bar" aria-hidden="true">
      <div class="qq-source-bar-inner" />
    </div>

    <div v-else-if="isQueued" class="qq-source-note">
      <app-icon :icon="TimeOutline" :size="15" />
      <span>排队中，等待调度器分配并发位</span>
    </div>

    <div v-else-if="isFailed" class="qq-source-error">
      <div class="qq-error-head">
        <app-icon :icon="AlertCircleOutline" :size="15" />
        <span>{{ errorMeta.label }}</span>
      </div>
      <p class="qq-error-msg">{{ status?.error?.message }}</p>
      <p class="qq-error-hint">{{ errorMeta.hint }}</p>
      <n-button size="tiny" secondary :loading="retrying" @click="emit('retry', sourceId)">
        <template #icon>
          <app-icon :icon="RefreshOutline" />
        </template>
        重试该源
      </n-button>
    </div>

    <div v-else-if="incomplete(status)" class="qq-source-note">
      {{ status?.hint || '部分结果未取全，请复核来源。' }}
    </div>
    <div v-else-if="isOk" class="qq-source-note is-ok">
      <app-icon :icon="CheckmarkCircleOutline" :size="15" />
      <span>{{ status?.hint || '返回 ' + (status?.records ?? 0) + ' 条记录' }}</span>
      <n-tag v-if="status?.cached || status?.state === 'cached'" size="tiny" :bordered="false" type="warning">来自缓存</n-tag>
    </div>
  </n-card>
</template>

<style scoped>
.qq-source-card {
  height: 100%;
  transition: border-color 0.2s ease;
}

.qq-source-card.is-failed {
  border-color: color-mix(in srgb, var(--qq-danger) 38%, transparent);
}

.qq-source-card.is-running {
  border-color: var(--qq-primary-edge);
}

.qq-source-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.qq-source-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.qq-source-name {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.35;
}

.qq-source-id {
  color: var(--qq-text-soft);
  font-size: 11.5px;
}

.qq-source-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.qq-source-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.qq-source-bar {
  margin-top: 12px;
  height: 3px;
  border-radius: 999px;
  background: var(--qq-surface-2);
  overflow: hidden;
}

.qq-source-bar-inner {
  width: 38%;
  height: 100%;
  border-radius: 999px;
  background: var(--qq-primary);
  animation: qq-indeterminate 1.25s ease-in-out infinite;
}

@keyframes qq-indeterminate {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(320%);
  }
}

.qq-source-note {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 12px;
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.qq-source-note.is-ok {
  color: var(--qq-text-dim);
}

.qq-source-note.is-ok :deep(.n-icon) {
  color: var(--qq-primary);
}

.qq-source-error {
  margin-top: 12px;
  border-top: 1px dashed var(--qq-border);
  padding-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.qq-error-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--qq-danger);
}

.qq-error-msg {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--qq-text);
}

.qq-error-hint {
  margin: 0 0 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--qq-text-dim);
}
</style>
