<script setup lang="ts">
import { computed } from 'vue'

import { NCard, NTag } from 'naive-ui'

import {
  FunnelOutline,
  InformationCircleOutline,
  PieChartOutline,
  TimeOutline,
  WarningOutline,
} from '@vicons/ionicons5'

import type { EntityLookupResponse } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import { useSourcesStore } from '@/stores/sources'
import { formatDateTime, formatDuration } from '@/utils/datetime'

import { buildOverview } from './grouping'

/**
 * 结果概览（右栏）。
 *
 * 只展示聚合数字，不接受交互：总条数、口径覆盖、按类别分布、耗时。
 *
 * 数字纪律（上一版四个口径数打架就是这里破的）：
 * - 记录类数字取后端 `summary`；
 * - 口径覆盖取 `buildCoverage`（已查 = channels.length，有返回 = summary.channels_ok，
 *   **口径总数 = 已查 + 按设计未查**）；
 * - 「数据源」是另一回事（`/api/sources` 的适配器数），这里只作为定义说明出现，
 *   绝不与口径数混用。
 */
const props = withDefaults(
  defineProps<{
    result: EntityLookupResponse
    /** 当前是否处于「只看可能不相关」筛选态 */
    unrelatedOnly?: boolean
  }>(),
  { unrelatedOnly: false },
)

const emit = defineEmits<{ (event: 'toggle-unrelated'): void }>()

const sources = useSourcesStore()
const overview = computed(() => buildOverview(props.result))
const maxCount = computed(() => overview.value.byCategory.reduce((max, item) => Math.max(max, item.count), 0) || 1)

/** 数据源（适配器）数：只来自 `/api/sources`，取不到就不显示这一行 */
const sourceCount = computed(() => sources.items.length)
</script>

<template>
  <n-card size="small" class="qq-overview-card">
    <div class="qq-overview-head">
      <app-icon :icon="PieChartOutline" :size="15" tone="primary" />
      <h3 class="qq-overview-title">概览</h3>
    </div>

    <div class="qq-overview-stats">
      <div class="qq-overview-stat">
        <span class="qq-overview-num">{{ overview.totalRecords }}</span>
        <span class="qq-overview-label">总条数</span>
      </div>
      <div class="qq-overview-stat">
        <span class="qq-overview-num is-success">{{ overview.validCount }}</span>
        <span class="qq-overview-label">有效</span>
      </div>
      <div class="qq-overview-stat">
        <span class="qq-overview-num is-danger">{{ overview.revokedCount }}</span>
        <span class="qq-overview-label">已注销 / 吊销</span>
      </div>
      <div class="qq-overview-stat">
        <span class="qq-overview-num">{{ overview.queried }}</span>
        <span class="qq-overview-label">已查口径</span>
      </div>
      <div class="qq-overview-stat">
        <span class="qq-overview-num is-success">{{ overview.ok }}</span>
        <span class="qq-overview-label">有返回</span>
      </div>
      <div class="qq-overview-stat">
        <span class="qq-overview-num is-accent">{{ overview.skipped }}</span>
        <span class="qq-overview-label">按设计未查询</span>
      </div>
    </div>

    <!-- 口径定义：四个数字打架的根因是没人写清「什么算一个口径」，这里写死 -->
    <div class="qq-overview-def">
      <div class="qq-overview-def-head">
        <app-icon :icon="InformationCircleOutline" :size="12" tone="soft" />
        <span>口径怎么算</span>
      </div>
      <ul class="qq-overview-def-list">
        <li>
          口径总数 = 已查 <b>{{ overview.queried }}</b> + 按设计未查 <b>{{ overview.skipped }}</b> =
          <b>{{ overview.total }}</b>
        </li>
        <li>
          有返回 <b>{{ overview.ok }}</b> · 失败 <b>{{ overview.failed }}</b> · 应答但无记录
          <b>{{ overview.negative }}</b>
        </li>
        <li class="qq-soft">
          记录数、有返回口径数取后端 <span class="qq-mono">summary</span>；清单取
          <span class="qq-mono">channels</span> / <span class="qq-mono">skipped</span>。
        </li>
        <li v-if="sourceCount" class="qq-soft">
          数据源 <b>{{ sourceCount }}</b> 个是后端适配器数（<span class="qq-mono">/api/sources</span>），
          与「口径」不是一回事：一个口径可能由一个或多个数据源承担。
        </li>
      </ul>
    </div>

    <!-- 可能不相关：上游模糊匹配带回来的别家公司记录（后端 related=false） -->
    <div v-if="overview.unrelatedCount" class="qq-overview-unrelated" :class="{ 'is-active': unrelatedOnly }">
      <div class="qq-overview-unrelated-main">
        <app-icon :icon="WarningOutline" :size="13" tone="accent" />
        <span>
          可能不相关 <b>{{ overview.unrelatedCount }}</b> 条
        </span>
      </div>
      <p class="qq-small qq-soft">
        上游模糊匹配带回来的记录，主体名里没有你查的那个词；没有隐藏，但请逐条核对。
      </p>
      <button type="button" class="qq-overview-unrelated-btn" @click="emit('toggle-unrelated')">
        <app-icon :icon="FunnelOutline" :size="12" :tone="unrelatedOnly ? 'primary' : 'accent'" />
        {{ unrelatedOnly ? '显示全部记录' : '只看这些行' }}
      </button>
    </div>

    <div class="qq-overview-block">
      <div class="qq-overview-block-title">按类别分布</div>
      <ul v-if="overview.byCategory.length" class="qq-overview-categories">
        <li v-for="item in overview.byCategory" :key="item.key" class="qq-overview-category">
          <div class="qq-overview-category-head">
            <span class="qq-overview-category-label">{{ item.label }}</span>
            <span class="qq-overview-category-count">{{ item.count }}</span>
          </div>
          <div class="qq-overview-bar">
            <span :style="{ width: `${Math.max(6, (item.count / maxCount) * 100)}%` }" />
          </div>
        </li>
      </ul>
      <p v-else class="qq-small qq-soft">该主体在已接入的口径里没有命中任何记录。</p>
    </div>

    <div class="qq-overview-block">
      <div class="qq-overview-block-title">
        <app-icon :icon="TimeOutline" :size="12" tone="soft" />
        <span>耗时</span>
      </div>
      <div class="qq-overview-times">
        <span class="qq-overview-time-main">{{ formatDuration(overview.slowestMs) }}</span>
        <span class="qq-small qq-soft">并行口径，取最慢的一个（≈ 用户实际等待）</span>
      </div>
    </div>

    <div class="qq-overview-foot">
      <span class="qq-small qq-soft">生成于 {{ formatDateTime(result.generated_at) }}</span>
      <div class="qq-overview-tags">
        <n-tag v-if="overview.failed" size="tiny" :bordered="false" type="warning">
          {{ overview.failed }} 个未取到
        </n-tag>
        <n-tag v-if="overview.negative" size="tiny" :bordered="false" type="info">
          {{ overview.negative }} 个无记录
        </n-tag>
        <n-tag v-if="overview.skipped" size="tiny" :bordered="false" type="default">
          {{ overview.skipped }} 个未查询
        </n-tag>
      </div>
    </div>
  </n-card>
</template>

<style scoped>
.qq-overview-card {
  border-radius: var(--qq-radius);
}

.qq-overview-head {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 12px;
}

.qq-overview-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
  letter-spacing: -0.01em;
}

.qq-overview-stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.qq-overview-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 9px 11px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  min-width: 0;
}

.qq-overview-num {
  font-size: 19px;
  font-weight: 660;
  line-height: 1.15;
  color: var(--qq-primary);
  letter-spacing: -0.01em;
  font-variant-numeric: tabular-nums;
}

.qq-overview-num.is-success {
  color: var(--qq-success);
}

.qq-overview-num.is-danger {
  color: var(--qq-danger);
}

.qq-overview-num.is-accent {
  color: var(--qq-accent);
}

.qq-overview-label {
  font-size: 11px;
  color: var(--qq-text-soft);
}

/* 口径定义：小字、可读、不与统计卡抢视觉 */
.qq-overview-def {
  margin-top: 12px;
  padding: 10px 11px;
  border: 1px dashed var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
}

.qq-overview-def-head {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--qq-text-dim);
  margin-bottom: 6px;
}

.qq-overview-def-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--qq-text-dim);
}

.qq-overview-def-list b {
  color: var(--qq-text);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

/* 可能不相关：铜色块，点一下就筛出这些行 */
.qq-overview-unrelated {
  margin-top: 10px;
  padding: 9px 11px;
  border: 1px solid var(--qq-accent-edge);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-accent-soft);
}

.qq-overview-unrelated.is-active {
  border-color: var(--qq-primary-edge);
  background: var(--qq-primary-softer);
}

.qq-overview-unrelated-main {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--qq-text);
}

.qq-overview-unrelated-main b {
  color: var(--qq-accent);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.qq-overview-unrelated p {
  margin: 3px 0 6px;
  line-height: 1.6;
}

.qq-overview-unrelated-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: none;
  background: transparent;
  color: var(--qq-accent);
  font: inherit;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}

.qq-overview-unrelated-btn:hover {
  text-decoration: underline;
}

.qq-overview-block {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--qq-border);
}

.qq-overview-block-title {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--qq-text-dim);
  margin-bottom: 8px;
}

.qq-overview-categories {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qq-overview-category-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}

.qq-overview-category-label {
  color: var(--qq-text);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.qq-overview-category-count {
  color: var(--qq-text-dim);
  font-variant-numeric: tabular-nums;
}

.qq-overview-bar {
  margin-top: 3px;
  height: 3px;
  border-radius: 999px;
  background: var(--qq-surface-2);
  overflow: hidden;
}

.qq-overview-bar span {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--qq-primary);
  opacity: 0.75;
}

.qq-overview-times {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.qq-overview-time-main {
  font-size: 15px;
  font-weight: 650;
  color: var(--qq-accent);
  font-variant-numeric: tabular-nums;
}

.qq-overview-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--qq-border);
}

.qq-overview-tags {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
</style>
