<script setup lang="ts">
import { computed } from 'vue'

import { useRouter } from 'vue-router'

import { NButton, NCard, NTag } from 'naive-ui'

import {
  AlertCircleOutline,
  ArrowForwardOutline,
  BulbOutline,
  ChevronDownOutline,
  ChevronUpOutline,
  RefreshOutline,
  ShieldCheckmarkOutline,
} from '@vicons/ionicons5'

import AppIcon from '@/components/AppIcon.vue'
import { useInstitutionsStore } from '@/stores/institutions'
import { errorKindMeta } from '@/utils/errors'

import type { EntityMissingItem } from './grouping'

/**
 * 「未取到」清单：把失败的口径和「已查过但没有」分开讲。
 *
 * 这两件事对用户的意义完全相反——
 * - `blocked` / `captcha_required` / `timeout` 是**没查到**，不能当成「没有资质」；
 * - `not_found` 是**查过了没有**，本身就是一条负证据。
 *
 * 上一版把两类混在一张清单里、每类都铺一张卡，零结果时会铺出十几张一模一样的
 * 「负证据」。现在：
 * - 失败项逐条列（原因、错误码、可重试）；
 * - 负证据**合并成一张**（只列「机构 · 口径」并给一句说明），不再刷屏；
 * - `collapsible` 时默认收起，零结果态由总结卡上的按钮展开。
 */
const props = withDefaults(
  defineProps<{
    items: EntityMissingItem[]
    /** 是否可折叠（零结果态用；正常结果直接展开） */
    collapsible?: boolean
    /** 折叠状态（v-model:open） */
    open?: boolean
  }>(),
  { collapsible: false, open: true },
)

const emit = defineEmits<{
  (event: 'retry'): void
  (event: 'update:open', value: boolean): void
}>()

const router = useRouter()
const institutions = useInstitutionsStore()

const failed = computed(() => props.items.filter((item) => !item.negative))
const negatives = computed(() => props.items.filter((item) => item.negative))
const expanded = computed(() => !props.collapsible || props.open)

const retryable = computed(() =>
  failed.value.some((item) => ['blocked', 'timeout', 'upstream_error', 'captcha_failed', 'unknown'].includes(item.kind)),
)

function toggle(): void {
  emit('update:open', !props.open)
}

/** 只有机构目录里真有这个机构，才给「去机构速查」——不造一个点不动的按钮 */
function quickTarget(item: EntityMissingItem): string | null {
  if (!['captcha_required', 'blocked'].includes(item.kind)) return null
  const institution = institutions.find(item.institutionId)
  return institution ? institution.id : null
}

function openQuick(item: EntityMissingItem): void {
  const id = quickTarget(item)
  if (!id) return
  void router.push({
    name: 'quick-institution',
    params: { institutionId: id },
    query: item.channelId ? { channel: item.channelId } : {},
  })
}
</script>

<template>
  <n-card size="small" class="qq-missing-card">
    <div class="qq-missing-head">
      <app-icon :icon="AlertCircleOutline" :size="15" tone="warning" />
      <h3 class="qq-missing-title">覆盖与限制</h3>
      <span class="qq-missing-count">{{ items.length }} 项</span>
      <template v-if="failed.length || negatives.length">
        <span class="qq-missing-split">
          <template v-if="failed.length">未完成 {{ failed.length }}</template>
          <template v-if="failed.length && negatives.length"> · </template>
          <template v-if="negatives.length">未命中或未列入 {{ negatives.length }}</template>
        </span>
      </template>
      <button
        v-if="collapsible"
        type="button"
        class="qq-missing-toggle"
        :aria-expanded="expanded"
        @click="toggle"
      >
        {{ expanded ? '收起' : '展开明细' }}
        <app-icon :icon="expanded ? ChevronUpOutline : ChevronDownOutline" :size="12" />
      </button>
      <n-button v-else-if="retryable" size="tiny" quaternary class="qq-missing-retry" @click="emit('retry')">
        <template #icon>
          <app-icon :icon="RefreshOutline" :size="13" />
        </template>
        重新查询
      </n-button>
    </div>

    <p class="qq-missing-lede">
      请核对数据覆盖地区、快照时间与查询条件。未命中不能证明主体没有资质。
      <template v-if="!expanded">（已收起，点「展开明细」看每一条）</template>
    </p>

    <template v-if="expanded">
      <ul v-if="failed.length" class="qq-missing-list">
        <li v-for="item in failed" :key="item.key" class="qq-missing-item">
          <div class="qq-missing-row">
            <app-icon :icon="AlertCircleOutline" :size="13" tone="warning" />
            <span class="qq-missing-inst">{{ item.institution }}</span>
            <span class="qq-missing-dot">·</span>
            <span class="qq-missing-channel">{{ item.channel }}</span>
            <n-tag size="tiny" :bordered="false" :type="errorKindMeta(item.kind).tone">
              {{ ['partial', 'index_empty'].includes(item.kind) ? item.label : errorKindMeta(item.kind).label }}
            </n-tag>
            <span class="qq-missing-kind qq-mono">{{ item.kind }}</span>
            <button v-if="quickTarget(item)" type="button" class="qq-missing-link" @click="openQuick(item)">
              去机构速查
              <app-icon :icon="ArrowForwardOutline" :size="12" />
            </button>
          </div>
          <p class="qq-missing-msg">{{ item.message }}</p>
          <p v-if="!['partial', 'index_empty'].includes(item.kind) && !item.message.includes(errorKindMeta(item.kind).hint)" class="qq-missing-hint">
            <app-icon :icon="BulbOutline" :size="12" tone="soft" />
            <span>{{ errorKindMeta(item.kind).hint }}</span>
          </p>
        </li>
      </ul>

      <div v-if="negatives.length" class="qq-missing-negative">
        <div class="qq-missing-negative-head">
          <app-icon :icon="ShieldCheckmarkOutline" :size="13" tone="info" />
          <b>{{ negatives.length }} 项未命中或明确未列入</b>
        </div>
        <ul class="qq-missing-list">
          <li v-for="item in negatives" :key="item.key" class="qq-missing-item">
            <div class="qq-missing-row">
              <strong>{{ item.institution }} · {{ item.channel }}</strong>
              <n-tag size="tiny" :bordered="false" type="info">{{ item.label }}</n-tag>
            </div>
            <p v-if="item.message !== item.label" class="qq-missing-msg">{{ item.message }}</p>
          </li>
        </ul>
      </div>

      <div v-if="collapsible && retryable" class="qq-missing-foot">
        <n-button size="tiny" quaternary @click="emit('retry')">
          <template #icon>
            <app-icon :icon="RefreshOutline" :size="13" />
          </template>
          重新查询
        </n-button>
      </div>
    </template>
  </n-card>
</template>

<style scoped>
.qq-missing-card {
  border-radius: var(--qq-radius);
}

.qq-missing-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.qq-missing-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
  letter-spacing: -0.01em;
}

.qq-missing-count {
  font-size: 12px;
  color: var(--qq-warning);
  background: var(--qq-surface-2);
  border: 1px solid var(--qq-border);
  border-radius: 999px;
  padding: 1px 9px;
  white-space: nowrap;
}

.qq-missing-split {
  font-size: 11.5px;
  color: var(--qq-text-soft);
  font-variant-numeric: tabular-nums;
}

.qq-missing-retry {
  margin-left: auto;
}

.qq-missing-toggle {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  border: 1px solid var(--qq-border);
  background: var(--qq-surface-2);
  color: var(--qq-text-dim);
  font: inherit;
  font-size: 11.5px;
  line-height: 1.6;
  padding: 1px 9px;
  border-radius: 999px;
  cursor: pointer;
}

.qq-missing-toggle:hover {
  border-color: var(--qq-primary-edge);
  color: var(--qq-primary);
}

.qq-missing-lede {
  margin: 0 0 12px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--qq-text-soft);
}

.qq-missing-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.qq-missing-item {
  padding: 10px 12px;
  border: 1px solid var(--qq-border);
  border-left: 2px solid var(--qq-warning);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
}

.qq-missing-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12.5px;
}

.qq-missing-inst {
  font-weight: 600;
  color: var(--qq-text);
}

.qq-missing-dot {
  color: var(--qq-text-soft);
}

.qq-missing-channel {
  color: var(--qq-text-dim);
}

.qq-missing-kind {
  font-size: 11px;
  color: var(--qq-text-soft);
}

.qq-missing-link {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  border: none;
  background: transparent;
  color: var(--qq-primary);
  font: inherit;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}

.qq-missing-link:hover {
  text-decoration: underline;
}

.qq-missing-msg {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.65;
  color: var(--qq-text-dim);
  word-break: break-word;
}

.qq-missing-hint {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin: 4px 0 0;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--qq-text-soft);
}

/* 负证据：一条结论 + 一排口径小标签 */
.qq-missing-negative {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid var(--qq-border);
  border-left: 2px solid var(--qq-info);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
}

.qq-missing-negative-head {
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12.5px;
}

.qq-missing-negative-head b {
  color: var(--qq-text);
  font-weight: 600;
}

.qq-missing-chips {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.qq-missing-chip {
  font-size: 11.5px;
  line-height: 1.6;
  padding: 1px 8px;
  border-radius: 999px;
  border: 1px solid var(--qq-border);
  background: var(--qq-surface);
  color: var(--qq-text-dim);
  white-space: nowrap;
}

.qq-missing-chip-note {
  margin-left: 4px;
  color: var(--qq-info);
}

.qq-missing-foot {
  margin-top: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
