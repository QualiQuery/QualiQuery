<script setup lang="ts">
import { computed } from 'vue'

import { useRouter } from 'vue-router'

import { NButton, NCard, NTag, useMessage } from 'naive-ui'

import {
  ArrowForwardOutline,
  CopyOutline,
  DocumentTextOutline,
  FingerPrintOutline,
  LinkOutline,
} from '@vicons/ionicons5'

import type { EntityLookupResponse } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import { targetKindLabel } from '@/utils/detect'
import { formatDateTime } from '@/utils/datetime'
import { copyText } from '@/utils/format'

import { buildOverview } from './grouping'
import { entityTitle, resolutionText } from './text'

/**
 * 实体卡：回答「这次到底在查谁」。
 *
 * 域名输入是最容易看不懂的一条路径——用户以为在查域名，结果是一堆公司资质。
 * 所以解析链路必须显式画出来：域名 → 主办单位，而不是只写一个「主体类型」。
 */
const props = defineProps<{ result: EntityLookupResponse }>()

const router = useRouter()
const message = useMessage()

const overview = computed(() => buildOverview(props.result))
const title = computed(() => entityTitle(props.result))
const kind = computed(() => props.result.resolved?.kind ?? '')
const kindLabel = computed(() => targetKindLabel(kind.value))
const isDomain = computed(() => kind.value === 'domain')
const uscc = computed(() => props.result.resolved?.uscc ?? '')
const usccMissing = computed(() => !uscc.value && isDomain.value)

/**
 * 口径覆盖的一句话（与概览、导出同源，见 grouping.buildCoverage）：
 * 口径总数 = 已查 + 按设计未查，绝不再拿「数据源数」或目录估算数来充数。
 */
const coverageLine = computed(() => {
  const o = overview.value
  const parts = [`已查 ${o.queried}`, `有返回 ${o.ok}`]
  if (o.failed) parts.push(`失败 ${o.failed}`)
  if (o.skipped) parts.push(`按设计未查询 ${o.skipped}`)
  return `${parts.join(' · ')} · 共 ${o.total} 个口径`
})

/** 主体档案（原 /entity/:key 详情页）：查一次可以直接看矩阵视图 */
function openDetail(): void {
  const key = props.result.resolved?.entity_name || props.result.resolved?.value || props.result.query
  if (!key) return
  void router.push({ name: 'entity', params: { key } })
}

async function copyUscc(): Promise<void> {
  if (!uscc.value) return
  const ok = await copyText(uscc.value)
  if (ok) message.success('已复制统一社会信用代码')
  else message.error('复制失败')
}
</script>

<template>
  <n-card size="small" class="qq-entity-card">
    <div class="qq-entity-card-head">
      <div class="qq-entity-card-main">
        <div class="qq-entity-eyebrow">
          <app-icon :icon="FingerPrintOutline" :size="13" tone="primary" />
          <span>实体</span>
        </div>
        <h2 class="qq-entity-name">{{ title }}</h2>

        <div class="qq-entity-meta">
          <span class="qq-entity-meta-label">主体类型</span>
          <n-tag size="small" :bordered="false" type="primary">{{ kindLabel }}</n-tag>
          <span v-if="uscc" class="qq-entity-uscc">
            <app-icon :icon="FingerPrintOutline" :size="12" tone="soft" />
            <span class="qq-mono">{{ uscc }}</span>
            <n-button text size="tiny" title="复制统一社会信用代码" @click="copyUscc">
              <app-icon :icon="CopyOutline" :size="12" />
            </n-button>
          </span>
          <span v-else-if="usccMissing" class="qq-entity-uscc is-missing">
            统一社会信用代码：未解析出（域名查询先定位主办单位，需要 USCC 请用主体名或代码再查一次）
          </span>
        </div>
      </div>

      <div class="qq-entity-stats">
        <div class="qq-stat">
          <span class="qq-stat-num">{{ overview.totalRecords }}</span>
          <span class="qq-stat-label">记录</span>
        </div>
        <div class="qq-stat">
          <span class="qq-stat-num">{{ overview.categoryCount }}</span>
          <span class="qq-stat-label">类别</span>
        </div>
        <div class="qq-stat">
          <span class="qq-stat-num">{{ overview.queried }}</span>
          <span class="qq-stat-label">已查口径</span>
        </div>
        <div class="qq-stat">
          <span class="qq-stat-num">{{ overview.ok }}</span>
          <span class="qq-stat-label">有返回</span>
        </div>
      </div>
    </div>

    <!-- 解析链路：域名输入必须显式说明「先解析主办单位」 -->
    <div class="qq-entity-chain" :class="{ 'is-domain': isDomain }">
      <span class="qq-entity-chain-node">
        <app-icon :icon="LinkOutline" :size="13" :tone="isDomain ? 'accent' : 'soft'" />
        <span class="qq-mono">{{ result.resolved?.value || result.query }}</span>
      </span>
      <app-icon :icon="ArrowForwardOutline" :size="13" tone="soft" />
      <span class="qq-entity-chain-node">
        <span>{{ resolutionText(result.resolved) }}</span>
      </span>
      <template v-if="isDomain">
        <app-icon :icon="ArrowForwardOutline" :size="13" tone="soft" />
        <span class="qq-entity-chain-node is-target">{{ title }}</span>
      </template>
    </div>

    <div class="qq-entity-card-foot">
      <div class="qq-entity-foot-main">
        <span class="qq-small qq-soft">
          生成时间 {{ formatDateTime(result.generated_at) }}
          <template v-if="result.query && result.query !== title"> · 查询词 {{ result.query }}</template>
        </span>
        <!-- 口径覆盖：口径总数 = 已查 + 按设计未查（来源：后端 summary + skipped） -->
        <span class="qq-entity-coverage">{{ coverageLine }}</span>
      </div>
      <n-button size="tiny" quaternary @click="openDetail">
        <template #icon>
          <app-icon :icon="DocumentTextOutline" :size="13" />
        </template>
        主体档案
      </n-button>
    </div>
  </n-card>
</template>

<style scoped>
.qq-entity-card {
  border-radius: var(--qq-radius);
}

.qq-entity-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}

.qq-entity-card-main {
  min-width: 0;
}

.qq-entity-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--qq-primary);
  margin-bottom: 6px;
}

.qq-entity-name {
  margin: 0;
  font-size: 21px;
  line-height: 1.35;
  font-weight: 650;
  letter-spacing: -0.02em;
  word-break: break-word;
}

.qq-entity-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.qq-entity-meta-label {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.qq-entity-uscc {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--qq-text-dim);
}

.qq-entity-uscc.is-missing {
  font-size: 11.5px;
  color: var(--qq-text-soft);
  line-height: 1.6;
}

.qq-entity-stats {
  display: flex;
  align-items: stretch;
  gap: 10px;
}

.qq-stat {
  min-width: 74px;
  padding: 8px 12px;
  border: 1px solid var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.qq-stat-num {
  font-size: 18px;
  font-weight: 650;
  color: var(--qq-primary);
  line-height: 1.2;
}

.qq-stat-label {
  font-size: 11px;
  color: var(--qq-text-soft);
}

/* 解析链路：铜色留给「域名 → 主体」这条需要用户注意的转换 */
.qq-entity-chain {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px dashed var(--qq-border);
  border-radius: var(--qq-radius-sm);
  background: var(--qq-surface-2);
  font-size: 12.5px;
  color: var(--qq-text-dim);
}

.qq-entity-chain.is-domain {
  border-color: var(--qq-accent-edge);
  background: var(--qq-accent-soft);
}

.qq-entity-chain-node {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  word-break: break-word;
}

.qq-entity-chain-node.is-target {
  font-weight: 600;
  color: var(--qq-text);
}

.qq-entity-chain.is-domain .qq-entity-chain-node .qq-mono {
  color: var(--qq-accent);
}

.qq-entity-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--qq-border);
}

.qq-entity-foot-main {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.qq-entity-coverage {
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--qq-text-dim);
  font-variant-numeric: tabular-nums;
}

@media (max-width: 1000px) {
  .qq-entity-stats {
    width: 100%;
  }

  .qq-stat {
    flex: 1;
    min-width: 0;
  }
}
</style>
