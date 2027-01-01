<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import {
  NAlert,
  NButton,
  NDataTable,
  NPagination,
  NSelect,
  NTag,
  useMessage,
  type DataTableColumns,
  type SelectOption,
} from 'naive-ui'
import AppIcon from '@/components/AppIcon.vue'

import { RefreshOutline } from '@vicons/ionicons5'

import type { Job, JobState, PerSourceStatus } from '@/api/types'
import EmptyState from '@/components/EmptyState.vue'
import JobDetailDrawer from '@/components/JobDetailDrawer.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useJobsStore } from '@/stores/jobs'
import { targetKindLabel } from '@/utils/detect'
import { formatDateTime, jobDuration } from '@/utils/datetime'
import { incomplete, jobStateMeta, queryModeLabel } from '@/utils/errors'

/** 任务队列：作业列表 + 详情抽屉（per-source 状态/耗时/错误分类）+ 失败源一键重试。 */
const viewport = window.matchMedia('(max-width: 1160px)')
const narrow = ref(viewport.matches)
function resize() { narrow.value = viewport.matches }
viewport.addEventListener('change', resize)
onBeforeUnmount(() => viewport.removeEventListener('change', resize))
const jobsStore = useJobsStore()
const route = useRoute()
const router = useRouter()
const message = useMessage()

const page = ref(1)
const pageSize = ref(20)
const stateFilter = ref<string>('')
const drawerShow = ref(false)
const activeJobId = ref<string | null>(null)
const refreshing = ref(false)

let refreshTimer: ReturnType<typeof setInterval> | null = null

const stateOptions: SelectOption[] = [
  { label: '全部状态', value: '' },
  { label: '排队中', value: 'queued' },
  { label: '运行中', value: 'running' },
  { label: '部分成功', value: 'partial' },
  { label: '已完成', value: 'done' },
  { label: '失败', value: 'failed' },
]

function stateOf(job: Job): string {
  return jobsStore.liveJob(job.id)?.state ?? job.state
}

function perSourceOf(job: Job): Record<string, PerSourceStatus> {
  return jobsStore.liveJob(job.id)?.perSource ?? job.per_source
}

function okCount(job: Job): number {
  return Object.values(perSourceOf(job)).filter((status) => (status.state === 'ok' || status.state === 'cached') && !incomplete(status)).length
}

function failedCount(job: Job): number {
  return Object.values(perSourceOf(job)).filter((status) => status.state === 'failed').length
}

function recordCount(job: Job): number {
  const live = jobsStore.liveJob(job.id)
  return live?.recordsReady ? live.records.length : (job.count ?? job.records?.length ?? 0)
}

const columns = computed<DataTableColumns<Job>>(() => narrow.value ? [{
  title: '查询作业',
  key: 'summary',
  render: (job) => {
    const meta = jobStateMeta(stateOf(job))
    return h('div', { class: 'qq-job-card' }, [
      h('strong', job.target.value),
      h('div', { class: 'qq-small qq-soft' }, formatDateTime(job.created_at) + ' · ' + queryModeLabel(job.mode)),
      h('div', { class: 'qq-row' }, [
        h(NTag, { size: 'small', bordered: false, type: meta.tone }, { default: () => meta.label }),
        h('span', recordCount(job) + ' 条 · ' + okCount(job) + '/' + job.sources.length + ' 源完整'),
        h(NButton, { size: 'small', secondary: true, onClick: (event: MouseEvent) => {
          event.stopPropagation()
          openDetail(job)
        } }, { default: () => '详情' }),
      ]),
    ])
  },
}] : [
  {
    title: '查询目标',
    key: 'target',
    minWidth: 200,
    render: (job) =>
      h('div', { class: 'qq-job-target-cell' }, [
        h('span', { class: 'qq-mono' }, job.target.value),
        h(NTag, { size: 'tiny', bordered: false, type: 'info' }, { default: () => targetKindLabel(job.target.kind) }),
      ]),
  },
  {
    title: '模式',
    key: 'mode',
    width: 140,
    render: (job) => h('span', { class: 'qq-small qq-muted' }, queryModeLabel(job.mode)),
  },
  {
    title: '状态',
    key: 'state',
    width: 120,
    render: (job) => {
      const meta = jobStateMeta(stateOf(job))
      return h(NTag, { size: 'small', bordered: false, type: meta.tone }, { default: () => meta.label })
    },
  },
  {
    title: '源',
    key: 'sources',
    width: 170,
    render: (job) => {
      const ok = okCount(job)
      const failed = failedCount(job)
      const total = Object.keys(perSourceOf(job)).length
      const tags = [
        h('span', { class: 'qq-small qq-muted' }, `${ok}/${total} 成功`),
      ]
      if (failed > 0) {
        tags.push(h(NTag, { size: 'tiny', bordered: false, type: 'error' }, { default: () => `${failed} 失败` }))
      }
      return h('div', { class: 'qq-source-cell' }, tags)
    },
  },
  {
    title: '记录',
    key: 'records',
    width: 80,
    render: (job) => h('span', recordCount(job)),
  },
  {
    title: '创建时间',
    key: 'created_at',
    width: 150,
    render: (job) => formatDateTime(job.created_at),
  },
  {
    title: '耗时',
    key: 'duration',
    width: 110,
    render: (job) => {
      const live = jobsStore.liveJob(job.id)
      return jobDuration(job.created_at, live?.finishedAt ?? job.finished_at)
    },
  },
  {
    title: '操作',
    key: 'actions',
    width: 90,
    render: (job) =>
      h(
        NButton,
        {
          size: 'tiny',
          quaternary: true,
          onClick: (event: MouseEvent) => {
            event.stopPropagation()
            openDetail(job)
          },
        },
        { default: () => '详情' },
      ),
  },
])

const rowKey = (job: Job): string => job.id

const rowProps = (job: Job) => ({
  style: 'cursor: pointer;',
  onClick: () => openDetail(job),
})

async function load(reset = false, silent = false): Promise<void> {
  if (reset) page.value = 1
  if (!silent) refreshing.value = true
  await jobsStore.fetchList({
    limit: pageSize.value,
    offset: (page.value - 1) * pageSize.value,
    state: stateFilter.value as JobState | '',
  })
  if (!silent) refreshing.value = false
}

function handlePage(next: number): void {
  page.value = next
  void load()
}

function handlePageSize(size: number): void {
  pageSize.value = size
  page.value = 1
  void load()
}

function handleStateFilter(value: string): void {
  stateFilter.value = value
  void load(true)
}

function openDetail(job: Job): void {
  activeJobId.value = job.id
  drawerShow.value = true
}

function handleRetried(jobId: string): void {
  message.success('已创建重试作业，可在列表查看进度')
  void load()
  activeJobId.value = jobId
}

function handleDrawerShow(value: boolean): void {
  drawerShow.value = value
  if (!value) void load()
}

onMounted(() => {
  void load()
  const queryJob = route.query.job
  if (typeof queryJob === 'string' && queryJob) {
    activeJobId.value = queryJob
    drawerShow.value = true
    void router.replace({ name: 'jobs' })
  }
  refreshTimer = setInterval(() => {
    if (!drawerShow.value) void load(false, true)
  }, 6000)
})

onBeforeUnmount(() => {
  if (refreshTimer) clearInterval(refreshTimer)
  refreshTimer = null
})
</script>

<template>
  <div class="qq-page">
    <page-header
      title="任务队列"
      subtitle="工作台的每个关键词生成一个作业。点开详情查看各源进度和失败原因。"
    >
      <template #actions>
        <n-select
          v-model:value="stateFilter"
          :options="stateOptions"
          size="small"
          style="width: 130px"
          @update:value="handleStateFilter"
        />
        <n-button size="small" secondary :loading="refreshing" @click="load()">
          <template #icon>
            <app-icon :icon="RefreshOutline" />
          </template>
          刷新
        </n-button>
      </template>
    </page-header>

    <n-data-table
      v-if="!jobsStore.listError"
      :columns="columns"
      :data="jobsStore.jobList"
      :loading="jobsStore.listLoading"
      :row-key="rowKey"
      :row-props="rowProps"
      :bordered="false"
      :single-line="false"
      size="small"
    >
      <template #empty>
        <empty-state :description="jobsStore.listLoading ? '正在读取作业…' : stateFilter ? '当前筛选下没有作业' : '还没有作业。可在工作台提交单条或批量查询。'" size="small">
          <template #action>
            <n-button v-if="stateFilter" size="small" @click="handleStateFilter('')">查看全部作业</n-button>
            <n-button v-else-if="!jobsStore.listLoading" size="small" @click="router.push({ name: 'console' })">去工作台</n-button>
          </template>
        </empty-state>
      </template>
    </n-data-table>

    <div v-if="jobsStore.total && !jobsStore.listError" class="qq-table-foot">
      <span class="qq-small qq-soft">共 {{ jobsStore.total }} 个作业</span>
      <n-pagination
        :page="page"
        :page-size="pageSize"
        :item-count="jobsStore.total"
        :page-sizes="[20, 50, 100]"
        :show-size-picker="!narrow"
        :simple="narrow"
        :page-slot="7"
        @update:page="handlePage"
        @update:page-size="handlePageSize"
      />
    </div>

    <n-alert v-if="jobsStore.listError" type="error" :show-icon="false">
      {{ jobsStore.listError }}
    </n-alert>

    <job-detail-drawer
      :show="drawerShow"
      :job-id="activeJobId"
      @update:show="handleDrawerShow"
      @retried="handleRetried"
    />
  </div>
</template>

<style scoped>
.qq-table-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

:deep(.qq-job-target-cell) {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

:deep(.qq-source-cell) {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
:deep(.qq-job-card) { display: grid; gap: 8px; overflow-wrap: anywhere; }
</style>
