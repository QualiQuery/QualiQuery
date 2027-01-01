<script setup lang="ts">
import { computed, ref } from 'vue'

import { NCard, NTag } from 'naive-ui'

import { BusinessOutline, WarningOutline } from '@vicons/ionicons5'

import AppIcon from '@/components/AppIcon.vue'
import ResultTable from '@/components/ResultTable.vue'
import { useSourcesStore } from '@/stores/sources'
import { formatDuration } from '@/utils/datetime'
import type { IcpRowView } from '@/utils/icp'

import type { EntityGroup } from './grouping'

/**
 * 一个机构的资质清单。
 *
 * 组内表格**复用 ResultTable**：列定义仍来自 `GET /api/schema`（含按 source 的变体），
 * 全空列自动隐藏、多类别自动分段这些能力都不在这里重写。
 *
 * 本组件只负责三件事：
 * 1. 组标题（机构名 + N 条 + 各口径条数）；
 * 2. 把**非精确匹配**的行单独拆成一块（后端 `related === false`：上游模糊检索带回来的
 *    别家公司记录）。这些行不隐藏——隐藏会让用户以为「查不到」，但必须显著标注，
 *    否则用户会把别家的资质当成自家的；
 * 3. 分页状态；`printAll` 时摊平成整份结果（纸面上分页毫无意义）。
 *
 * `exportable: false`：导出走页面顶部的「导出 Markdown」，一个结果只给一个出口；
 * 行内「查看全部字段」照旧抛给页面开抽屉。
 */
const props = withDefaults(
  defineProps<{
    group: EntityGroup
    /** 查询主体：给 ResultTable 的导出/拷贝补「关键词」列 */
    subject?: string
    pageSize?: number
    /** 打印态：不分页，整组一次铺开 */
    printAll?: boolean
    /** 概览里点了「只看可能不相关」：本组只渲染非精确匹配那一块 */
    onlyUnrelated?: boolean
  }>(),
  { subject: '', pageSize: 20, printAll: false, onlyUnrelated: false },
)

const emit = defineEmits<{
  (event: 'inspect', row: IcpRowView): void
}>()

const sources = useSourcesStore()

/* 两张表各自的分页：精确匹配一张、非精确匹配一张，互不干扰 */
const page = ref(1)
const pageSize = ref(props.pageSize)
const unrelatedPage = ref(1)
const unrelatedPageSize = ref(props.pageSize)

const relatedRows = computed(() => props.group.rows.filter((row) => row.related))
const unrelatedRows = computed(() => props.group.rows.filter((row) => !row.related))
const hasRelated = computed(() => !props.onlyUnrelated && relatedRows.value.length > 0)
const hasUnrelated = computed(() => props.group.unrelatedCount > 0)

/** 打印时用「全部行」做一页；否则沿用用户当前选的分页 */
function effectivePage(current: number): number {
  return props.printAll ? 1 : current
}

function effectiveSize(current: number, total: number): number {
  return props.printAll ? Math.max(props.pageSize, total) : current
}

/** 组内每个口径的条数：口径是用户判断「哪家机构查到了什么」的最小单位 */
function channelSummary(): { label: string; count: number }[] {
  return props.group.channels.map((channel) => ({ label: channel.channel, count: channel.recordsCount }))
}

function sourceLine(): string {
  // 同一机构多个口径常共用同一个源（网信办四个口径都走备案系统）：去重后再展示
  const labels = props.group.channels.map((channel) => (channel.sourceId ? sources.label(channel.sourceId) : '未知'))
  return [...new Set(labels)].join(' · ')
}
</script>

<template>
  <n-card size="small" class="qq-group-card">
    <div class="qq-group-head">
      <div class="qq-group-head-main">
        <app-icon :icon="BusinessOutline" :size="15" tone="primary" />
        <h3 class="qq-group-name">{{ group.institution }}</h3>
        <span class="qq-group-count">{{ onlyUnrelated ? unrelatedRows.length : group.recordsCount }} 条</span>
        <span v-if="group.channels.length > 1" class="qq-small qq-soft">
          {{ group.channels.length }} 个口径
        </span>
        <!-- 主体核对提示：本组混进了模糊匹配带回来的、别家公司的记录 -->
        <span v-if="hasUnrelated" class="qq-group-warn" :title="`本组 ${group.unrelatedCount} 条需确认主体归属`">
          <app-icon :icon="WarningOutline" :size="12" tone="accent" />
          本组 {{ group.unrelatedCount }} 条主体待核
        </span>
      </div>
      <span class="qq-small qq-soft">最慢口径 {{ formatDuration(group.slowestMs) }}</span>
    </div>

    <n-tag v-if="group.channels.some(channel => channel.partial)" size="small" type="warning">部分结果，请留意覆盖范围</n-tag>
    <div class="qq-group-channels">
      <n-tag
        v-for="chip in channelSummary()"
        :key="chip.label"
        size="small"
        :bordered="false"
        class="qq-group-channel"
      >
        {{ chip.label }}
        <b class="qq-group-channel-count">{{ chip.count }}</b>
      </n-tag>
      <span class="qq-small qq-soft">来源：{{ sourceLine() }}</span>
    </div>

    <template v-for="item in group.channels" :key="item.key">
      <p v-if="item.notice" class="qq-notice">{{ item.channel }} · {{ item.notice }}</p>
    </template>

    <result-table
      v-if="hasRelated"
      :page="effectivePage(page)"
      :page-size="effectiveSize(pageSize, relatedRows.length)"
      :rows="relatedRows"
      :show-source="true"
      :subject="subject"
      :exportable="false"
      empty-text="该组的记录已被过滤为空"
      @update:page="page = $event"
      @update:page-size="pageSize = $event"
      @inspect="emit('inspect', $event)"
    />

    <!-- 非精确匹配：单独一块，给足视觉重量，绝不混进上面的表里 -->
    <div v-if="hasUnrelated" class="qq-group-unrelated" :class="{ 'is-only': onlyUnrelated }">
      <div class="qq-group-unrelated-head">
        <span class="qq-unrelated-tag">
          <app-icon :icon="WarningOutline" :size="11" tone="accent" />
          主体待核
        </span>
        <b>{{ unrelatedRows.length }} 条 · {{ group.institution }}</b>
        <span class="qq-small qq-soft">
          仅凭产品名称、简称或近似名称无法确认主体归属
        </span>
      </div>
      <result-table
        :page="effectivePage(unrelatedPage)"
        :page-size="effectiveSize(unrelatedPageSize, unrelatedRows.length)"
        :rows="unrelatedRows"
        :show-source="true"
        :subject="subject"
        :exportable="false"
        empty-text="没有非精确匹配的行"
        @update:page="unrelatedPage = $event"
        @update:page-size="unrelatedPageSize = $event"
        @inspect="emit('inspect', $event)"
      />
    </div>
  </n-card>
</template>

<style scoped>
.qq-notice { margin: 8px 0; color: var(--qq-text-dim); font-size: 12px; overflow-wrap: anywhere; }
.qq-group-card {
  border-radius: var(--qq-radius);
}

.qq-group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.qq-group-head-main {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}

.qq-group-name {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
  letter-spacing: -0.012em;
  word-break: break-word;
}

.qq-group-count {
  font-size: 12px;
  color: var(--qq-primary);
  background: var(--qq-primary-soft);
  border-radius: 999px;
  padding: 1px 9px;
  white-space: nowrap;
}

/* 铜色，不用 error 红：这是「需要核对」，不是「出错了」 */
.qq-group-warn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  line-height: 1.6;
  padding: 1px 9px;
  border-radius: 999px;
  color: var(--qq-accent);
  background: var(--qq-accent-soft);
  border: 1px solid var(--qq-accent-edge);
}

.qq-group-channels {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.qq-group-channel-count {
  margin-left: 5px;
  color: var(--qq-accent);
  font-weight: 650;
}

.qq-group-unrelated {
  margin-top: 14px;
  padding: 10px 12px 12px;
  border: 1px solid var(--qq-accent-edge);
  border-left: 2px solid var(--qq-accent);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-accent-soft);
}

.qq-group-unrelated.is-only {
  margin-top: 0;
}

.qq-group-unrelated-head {
  display: flex;
  align-items: baseline;
  gap: 7px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: 12.5px;
}

.qq-group-unrelated-head b {
  color: var(--qq-text);
  font-weight: 600;
}

.qq-unrelated-tag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.7;
  padding: 0 8px;
  border-radius: 999px;
  color: var(--qq-accent);
  background: var(--qq-surface);
  border: 1px solid var(--qq-accent-edge);
  white-space: nowrap;
}

/* 块内的表格底色跟卡片一致：铜色底只留在标题带，行仍可读 */
.qq-group-unrelated :deep(.qq-table) {
  background: var(--qq-surface);
}

/*
 * 行级标签：这一块里每一行都是 related === false 的记录。
 * ResultTable 只按「后端 schema 列」渲染单元格（本轮不允许改它），
 * 所以这里用 CSS 在每行首格追加一个「非精确匹配」小标签——
 * 效果等同于行内 tag，且不会混进正常表格。
 */
.qq-group-unrelated :deep(.qq-table tbody td:first-child)::after {
  content: '非精确匹配';
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border-radius: 999px;
  border: 1px solid var(--qq-accent-edge);
  background: var(--qq-accent-soft);
  color: var(--qq-accent);
  font-size: 10px;
  line-height: 1.7;
  white-space: nowrap;
  vertical-align: middle;
}

@media print {
  .qq-group-unrelated {
    border-color: #c9a877;
    background: #fdf8f0;
  }

  .qq-group-unrelated :deep(.qq-table tbody td:first-child)::after {
    border-color: #c9a877;
    background: #fdf8f0;
    color: #7a5320;
  }
}
</style>
