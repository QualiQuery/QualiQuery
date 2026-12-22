<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'

import {
  NAlert,
  NButton,
  NDataTable,
  NDrawer,
  NDrawerContent,
  NPagination,
  NSelect,
  NTag,
  useDialog,
  useMessage,
  type DataTableColumns,
  type SelectOption,
} from 'naive-ui'
import AppIcon from '@/components/AppIcon.vue'

import { RefreshOutline, TrashOutline } from '@vicons/ionicons5'

import { ApiError, historyApi } from '@/api'
import type { HistoryItem } from '@/api/types'
import EmptyState from '@/components/EmptyState.vue'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import { formatDateTime } from '@/utils/datetime'
import { ICP_TYPES } from '@/utils/icp'

/** 查询历史：类型 / 关键词 / 结果数 / 时间；点行看原始 payload，支持单删与清空。 */
const message = useMessage()
const dialog = useDialog()

const items = ref<HistoryItem[]>([])
const total = ref(0)
const loading = ref(false)
const error = ref<string | null>(null)
const page = ref(1)
const pageSize = ref(20)
const typeFilter = ref<string>('')

const drawerShow = ref(false)
const activeItem = ref<HistoryItem | null>(null)

const TYPE_LABELS: Record<string, string> = {
  aggregate: '聚合查询',
  entity: '企业主体',
  uscc: '统一社会信用代码',
  domain: '域名',
  license: '备案号',
}

function typeLabel(type: string): string {
  return ICP_TYPES.find((item) => item.value === type)?.label ?? TYPE_LABELS[type] ?? type
}

const typeOptions: SelectOption[] = [
  { label: '全部类型', value: '' },
  ...ICP_TYPES.map((item) => ({ label: item.label, value: item.value })),
  { label: '企业主体', value: 'entity' },
  { label: '统一社会信用代码', value: 'uscc' },
]

const columns = computed<DataTableColumns<HistoryItem>>(() => [
  {
    title: '类型',
    key: 'type',
    width: 130,
    render: (item) => h(NTag, { size: 'small', bordered: false, type: 'info' }, { default: () => typeLabel(item.type) }),
  },
  {
    title: '关键词',
    key: 'keyword',
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: (item) => h('span', { class: 'qq-mono' }, item.keyword),
  },
  {
    title: '结果数',
    key: 'result_count',
    width: 90,
    render: (item) => h('span', item.result_count),
  },
  {
    title: '时间',
    key: 'created_at',
    width: 160,
    render: (item) => formatDateTime(item.created_at),
  },
  {
    title: '操作',
    key: 'actions',
    width: 96,
    render: (item) =>
      h(
        NButton,
        {
          size: 'tiny',
          quaternary: true,
          onClick: (event: MouseEvent) => {
            event.stopPropagation()
            confirmDelete(item)
          },
        },
        {
          icon: () => h(AppIcon, { icon: TrashOutline, size: 15 }),
          default: () => '删除',
        },
      ),
  },
])

const rowKey = (item: HistoryItem): string | number => item.id

const rowProps = (item: HistoryItem) => ({
  style: 'cursor: pointer;',
  onClick: () => openDetail(item),
})

async function load(reset = false): Promise<void> {
  if (reset) page.value = 1
  loading.value = true
  error.value = null
  try {
    const response = await historyApi.list({
      limit: pageSize.value,
      offset: (page.value - 1) * pageSize.value,
      type: typeFilter.value,
    })
    items.value = response.items ?? []
    total.value = response.total ?? 0
  } catch (cause) {
    error.value = cause instanceof ApiError ? cause.message : '读取查询历史失败'
  } finally {
    loading.value = false
  }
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

function handleTypeFilter(value: string): void {
  typeFilter.value = value
  void load(true)
}

function openDetail(item: HistoryItem): void {
  activeItem.value = item
  drawerShow.value = true
}

function confirmDelete(item: HistoryItem): void {
  dialog.warning({
    title: '删除这条历史？',
    content: `关键词「${item.keyword}」的查询记录将被删除，不可恢复。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await historyApi.remove(item.id)
        message.success('已删除 1 条历史')
        if (items.value.length === 1 && page.value > 1) page.value -= 1
        await load()
      } catch (cause) {
        message.error(cause instanceof ApiError ? cause.message : '删除失败')
      }
    },
  })
}

function confirmClear(): void {
  if (total.value === 0) return
  dialog.warning({
    title: '清空全部历史？',
    content: `将删除 ${total.value} 条查询记录，不可恢复。`,
    positiveText: '全部清空',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const response = await historyApi.clear()
        message.success(`已清空 ${response.deleted} 条历史`)
        page.value = 1
        await load()
      } catch (cause) {
        message.error(cause instanceof ApiError ? cause.message : '清空失败')
      }
    },
  })
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="qq-page">
    <page-header title="查询历史" subtitle="每次查询的原始响应都留档：可回看、可核对、可删除。">
      <template #actions>
        <n-select
          :value="typeFilter"
          :options="typeOptions"
          size="small"
          style="width: 150px"
          @update:value="handleTypeFilter"
        />
        <n-button size="small" secondary :loading="loading" @click="load()">
          <template #icon>
            <app-icon :icon="RefreshOutline" />
          </template>
          刷新
        </n-button>
        <n-button size="small" tertiary type="error" :disabled="total === 0" @click="confirmClear">
          <template #icon>
            <app-icon :icon="TrashOutline" />
          </template>
          清空
        </n-button>
      </template>
    </page-header>

    <n-alert v-if="error" type="error" :show-icon="false">
      <div class="qq-row" style="justify-content: space-between; gap: 12px">
        <span>{{ error }}</span>
        <n-button size="tiny" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <n-data-table
      :columns="columns"
      :data="items"
      :loading="loading"
      :row-key="rowKey"
      :row-props="rowProps"
      :bordered="false"
      :single-line="false"
      size="small"
    >
      <template #empty>
        <empty-state description="还没有查询历史" size="small" />
      </template>
    </n-data-table>

    <div class="qq-table-foot">
      <span class="qq-small qq-soft">共 {{ total }} 条</span>
      <n-pagination
        :page="page"
        :page-size="pageSize"
        :item-count="total"
        :page-sizes="[20, 50, 100]"
        show-size-picker
        :page-slot="7"
        @update:page="handlePage"
        @update:page-size="handlePageSize"
      />
    </div>

    <n-drawer v-model:show="drawerShow" :width="640" placement="right">
      <n-drawer-content title="历史详情" closable :native-scrollbar="false">
        <template v-if="activeItem">
          <div class="qq-history-meta">
            <div class="qq-row" style="gap: 8px">
              <n-tag size="small" :bordered="false" type="info">{{ typeLabel(activeItem.type) }}</n-tag>
              <span class="qq-mono">{{ activeItem.keyword }}</span>
            </div>
            <div class="qq-row" style="gap: 18px">
              <span class="qq-small qq-soft">结果数：{{ activeItem.result_count }}</span>
              <span class="qq-small qq-soft">时间：{{ formatDateTime(activeItem.created_at) }}</span>
              <span class="qq-small qq-soft">记录 ID：{{ activeItem.id }}</span>
            </div>
          </div>

          <json-block :value="activeItem.payload" label="复制 payload" :max-height="520" />
        </template>

        <empty-state v-else description="没有选中的历史记录" />
      </n-drawer-content>
    </n-drawer>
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

.qq-history-meta {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  margin-bottom: 14px;
}
</style>
