<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { NButton, NCard, NTag } from 'naive-ui'

import { RefreshOutline, TrashOutline } from '@vicons/ionicons5'

import { logsApi } from '@/api'
import type { LogEntry } from '@/api/types'
import { subscribeLogStream, type Subscription } from '@/api/sse'
import { formatDateTime } from '@/utils/datetime'
import AppIcon from './AppIcon.vue'

/** 运行日志：recent 拉一次 + SSE 实时追加，卸载即断开。 */
const lines = ref<LogEntry[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const live = ref(false)

let subscription: Subscription | null = null

function levelTone(level: string): 'default' | 'info' | 'warning' | 'error' | 'success' {
  const value = level.toUpperCase()
  if (value.startsWith('ERROR') || value.startsWith('CRIT')) return 'error'
  if (value.startsWith('WARN')) return 'warning'
  if (value.startsWith('DEBUG')) return 'default'
  if (value.startsWith('INFO')) return 'info'
  return 'default'
}

function push(entry: LogEntry): void {
  lines.value = [...lines.value.slice(-199), entry]
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const response = await logsApi.recent(200)
    lines.value = response.items ?? []
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取日志失败'
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await load()
  subscription = subscribeLogStream({
    onLog: push,
    onOpen: () => {
      live.value = true
    },
    onTransportError: () => {
      live.value = false
    },
  })
})

onBeforeUnmount(() => {
  subscription?.close()
  subscription = null
})
</script>

<template>
  <n-card size="small" class="qq-log-card">
    <div class="qq-log-head">
      <div class="qq-row" style="gap: 8px">
        <span class="qq-section-title">运行日志</span>
        <n-tag size="tiny" :bordered="false" :type="live ? 'success' : 'default'">
          {{ live ? '实时' : '未连接' }}
        </n-tag>
        <span class="qq-small qq-soft">{{ lines.length }} 条</span>
      </div>
      <div class="qq-row" style="gap: 6px">
        <n-button size="tiny" quaternary :loading="loading" @click="load">
          <template #icon>
            <app-icon :icon="RefreshOutline" />
          </template>
          刷新
        </n-button>
        <n-button size="tiny" quaternary @click="lines = []">
          <template #icon>
            <app-icon :icon="TrashOutline" />
          </template>
          清空
        </n-button>
      </div>
    </div>

    <div v-if="error" class="qq-log-error">{{ error }}</div>
    <div v-else-if="lines.length === 0 && !loading" class="qq-log-empty qq-small qq-soft">
      暂无日志 — 发起一次查询后这里会出现调度器的输出
    </div>
    <div v-else class="qq-log-body">
      <div v-for="(line, index) in lines" :key="`${line.ts}-${index}`" class="qq-log-line">
        <span class="qq-log-ts qq-mono">{{ formatDateTime(line.ts) }}</span>
        <n-tag size="tiny" :bordered="false" :type="levelTone(line.level)" class="qq-log-level">{{ line.level }}</n-tag>
        <span class="qq-log-msg">{{ line.msg }}</span>
      </div>
    </div>
  </n-card>
</template>

<style scoped>
.qq-log-card {
  display: flex;
  flex-direction: column;
}

.qq-log-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.qq-log-body {
  max-height: 300px;
  overflow: auto;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.qq-log-line {
  display: grid;
  grid-template-columns: 110px 64px 1fr;
  align-items: baseline;
  gap: 8px;
  font-size: 12px;
  font-family: var(--qq-mono);
  line-height: 1.6;
}

.qq-log-ts {
  color: var(--qq-text-soft);
  white-space: nowrap;
}

.qq-log-msg {
  color: var(--qq-text-dim);
  word-break: break-all;
}

.qq-log-level {
  justify-self: start;
}

.qq-log-empty {
  padding: 16px;
  border: 1px dashed var(--qq-border);
  border-radius: var(--qq-radius-sm);
  text-align: center;
}

.qq-log-error {
  padding: 10px 12px;
  border-radius: var(--qq-radius-sm);
  background: color-mix(in srgb, var(--qq-danger) 10%, transparent);
  color: var(--qq-danger);
  font-size: 12.5px;
}
</style>
